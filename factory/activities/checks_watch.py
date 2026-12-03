"""Checks runs inside a builder session: heartbeat while they live, kill them past the cap.

A checks run starts either from our Stop hook (we hold the process) or from the builder's Bash tool (found
under /proc by cmdline + cwd). While it lives the agent activity heartbeats; past `CHECKS_CAP` the watch kills
the process group, records why, and cancels the task running the SDK query loop (see `_run_agent`).
"""

import asyncio
import os
import signal
import time
from pathlib import Path
from typing import Callable

from temporalio import activity

from factory.core.models import CHECKS_CAP

INTERVAL = 30.0  # seconds between heartbeats
PROBE_SECONDS = 15.0  # how long to look for a Bash-started checks process
STOP_TAIL = 40  # lines of failing checks output sent back to the builder


class ChecksTimeout(Exception):
    """A checks run in the builder's session passed the cap; the build stops without retry."""


def _stat(pid: int) -> tuple[str, int] | None:
    """(state, ppid) of a live process, or None. Fields after the parenthesised comm are space-separated."""
    try:
        rest = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    except (OSError, IndexError):
        return None
    return rest[0], int(rest[1])


def alive(pid: int) -> bool:
    st = _stat(pid)
    return st is not None and st[0] not in ("Z", "X")


def descendants(root: int) -> list[int]:
    """Live descendants of `root`, ascending pid."""
    children: dict[int, list[int]] = {}
    for d in Path("/proc").iterdir():
        if d.name.isdigit() and (st := _stat(int(d.name))):
            children.setdefault(st[1], []).append(int(d.name))
    out, todo = [], [root]
    while todo:
        for c in children.get(todo.pop(), []):
            out.append(c)
            todo.append(c)
    return sorted(out)


def find_checks_process(checks_cmd: str, worktree: str, root: int | None = None) -> int | None:
    """The first descendant of `root` (default: this worker) running `checks_cmd` with cwd `worktree`."""
    want = os.path.realpath(worktree)
    for pid in descendants(root or os.getpid()):
        try:
            cmdline = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
            cwd = os.readlink(f"/proc/{pid}/cwd")
        except OSError:
            continue
        if checks_cmd in cmdline and os.path.realpath(cwd) == want and alive(pid):
            return pid
    return None


def kill_tree(pid: int) -> None:
    """Kill the process's group, unless it shares ours (then kill it and its descendants)."""
    try:
        pgid = os.getpgid(pid)
        if pgid != os.getpgrp():
            os.killpg(pgid, signal.SIGKILL)
            return
    except OSError:
        pass
    for p in [pid, *descendants(pid)]:
        try:
            os.kill(p, signal.SIGKILL)
        except OSError:
            pass


class ChecksWatch:
    """One per builder session. `owner` is the task running the SDK query loop, cancelled on the cap."""

    def __init__(self, worktree: str, checks_cmd: str, round: int, owner: asyncio.Task | None,
                 cap: float = CHECKS_CAP.total_seconds(), interval: float = INTERVAL,
                 probe_seconds: float = PROBE_SECONDS, heartbeat: Callable[..., None] = activity.heartbeat):
        self.worktree, self.checks_cmd, self.round, self.owner = worktree, checks_cmd, round, owner
        self.cap, self.interval, self.probe_seconds, self.heartbeat = cap, interval, probe_seconds, heartbeat
        self.overrun = ""  # set when a run passed the cap
        self._tasks: set[asyncio.Task] = set()

    def _spawn(self, coro) -> asyncio.Task:
        t = asyncio.create_task(coro)
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)
        return t

    def watch_pid(self, pid: int) -> asyncio.Task:
        return self._spawn(self._watch(pid))

    def watch_probe(self) -> asyncio.Task:
        """Find the checks process the builder's Bash call is about to start, then watch it."""
        return self._spawn(self._probe())

    async def _probe(self) -> None:
        deadline = time.monotonic() + self.probe_seconds
        while time.monotonic() < deadline:
            if pid := find_checks_process(self.checks_cmd, self.worktree):
                return await self._watch(pid)
            await asyncio.sleep(0.5)
        activity.logger.warning("checks watch: no checks process found in %s", self.worktree) \
            if activity.in_activity() else None

    async def _watch(self, pid: int) -> None:
        start = time.monotonic()
        while alive(pid):
            elapsed = time.monotonic() - start
            if elapsed >= self.cap:
                kill_tree(pid)
                self.overrun = f"The checks ran over {int(self.cap // 60)} min in round {self.round}."
                if self.owner:
                    self.owner.cancel()
                return
            self.heartbeat(f"checks running {int(elapsed) // 60}m{int(elapsed) % 60}s")
            await asyncio.sleep(min(self.interval, self.cap - elapsed))

    async def run_checks(self) -> tuple[int, str]:
        """Run the checks in the worktree under this watch. Returns (exit code, combined output)."""
        proc = await asyncio.create_subprocess_exec(
            "bash", "-c", self.checks_cmd, cwd=self.worktree, start_new_session=True,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        self.watch_pid(proc.pid)
        out, _ = await proc.communicate()
        return proc.returncode, out.decode(errors="replace")

    def close(self) -> None:
        for t in list(self._tasks):
            t.cancel()


def builder_hooks(watch: ChecksWatch) -> dict:
    """Stop: run the checks and block the stop on failure. PreToolUse(Bash): watch a builder-started run."""
    from claude_agent_sdk import HookMatcher

    async def on_stop(data, _tool_use_id, _ctx) -> dict:
        if data.get("stop_hook_active"):
            return {}
        code, out = await watch.run_checks()
        if code == 0:
            return {}
        tail = "\n".join(out.rstrip().splitlines()[-STOP_TAIL:])
        return {"decision": "block",
                "reason": f"The checks fail in your worktree (exit {code}); the gate will reject this build. "
                          f"Fix it, or write STATUS: BLOCKED in build.md if you can't.\n\n"
                          f"Last {STOP_TAIL} lines:\n{tail}"}

    async def on_bash(data, _tool_use_id, _ctx) -> dict:
        if watch.checks_cmd in (data.get("tool_input") or {}).get("command", ""):
            watch.watch_probe()
        return {}

    timeout = CHECKS_CAP.total_seconds() + 60
    return {"Stop": [HookMatcher(hooks=[on_stop], timeout=timeout)],
            "PreToolUse": [HookMatcher(matcher="Bash", hooks=[on_bash])]}


def bash_env() -> dict[str, str]:
    """Let a builder's Bash call outlive the cap, so our cap fires first."""
    ms = str(int(CHECKS_CAP.total_seconds() + 60) * 1000)
    return {"BASH_DEFAULT_TIMEOUT_MS": ms, "BASH_MAX_TIMEOUT_MS": ms}
