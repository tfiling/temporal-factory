"""Report leftovers that can point to factory bugs. Run in the worker container by scripts/reset-temporal.sh.

Read-only: prints one line per finding and a summary; exit code 0 either way.
"""

import asyncio
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from temporalio.client import Client, WorkflowExecutionStatus

QUEUE_ID = "factory-queue"
DATA = Path(os.environ.get("FACTORY_DATA", "/data"))
WORKER_UP = os.environ.get("WORKER_UP") == "1"  # queries need a running worker
found = 0


def report(kind: str, msg: str) -> None:
    global found
    found += 1
    print(f"  [{kind}] {msg}")


def age(t: datetime | None) -> str:
    if t is None:
        return "?"
    s = int((datetime.now(timezone.utc) - t).total_seconds())
    return f"{s // 3600}h{s % 3600 // 60:02d}m" if s >= 3600 else f"{s // 60}m"


async def workflows(client: Client) -> set[str]:
    """Checks open and failed workflows. Returns the ids of running workflows."""
    print("Temporal workflows:")
    running: dict[str, object] = {}
    async for wf in client.list_workflows("ExecutionStatus='Running'"):
        running[wf.id] = wf
    for wf_id, wf in running.items():
        d = await client.get_workflow_handle(wf_id, run_id=wf.run_id).describe()
        parent = d.raw_description.workflow_execution_info.parent_execution.workflow_id
        stage = ""
        if WORKER_UP and wf.workflow_type != "FactoryQueueWorkflow":
            try:
                st = await asyncio.wait_for(client.get_workflow_handle(wf_id).query("status"), 10)
                stage = f", stage {st.get('stage')}"
            except Exception as e:  # noqa: BLE001
                stage = f", status query failed: {type(e).__name__}"
        report("open", f"{wf.workflow_type} {wf_id} running {age(wf.start_time)}{stage}"
                       f"{f', parent {parent}' if parent else ''}")
        if parent and parent not in running:
            report("orphan", f"{wf_id}: parent {parent} is not running, so nothing tracks its concurrency slot")
        for a in d.raw_description.pending_activities:
            failure = a.last_failure.message.splitlines()[0][:160] if a.last_failure.message else ""
            if a.attempt > 1 or failure:
                report("stuck activity", f"{wf_id}: {a.activity_type.name} attempt {a.attempt}"
                                         f"{f': {failure}' if failure else ''}")
        if d.raw_description.workflow_execution_info.history_length > 2000:
            report("big history", f"{wf_id}: {d.raw_description.workflow_execution_info.history_length} events")
    for status in ("Failed", "TimedOut", "Terminated", "Canceled"):
        async for wf in client.list_workflows(f"ExecutionStatus='{status}'"):
            why = ""
            if status == "Failed":
                async for ev in client.get_workflow_handle(wf.id, run_id=wf.run_id).fetch_history_events():
                    if ev.HasField("workflow_execution_failed_event_attributes"):
                        f = ev.workflow_execution_failed_event_attributes.failure
                        while f.HasField("cause"):  # "Activity task failed" wraps the real error
                            f = f.cause
                        why = ": " + (f.message.splitlines() or [""])[0][:160]
            report(status.lower(), f"{wf.workflow_type} {wf.id}, closed {age(wf.close_time)} ago{why}")
    return set(running)


async def queue(client: Client, running: set[str]) -> None:
    print("Queue state:")
    if QUEUE_ID not in running:
        print("  queue not running")
        return
    if not WORKER_UP:
        print("  worker down: can't query the queue")
        return
    try:
        st = await asyncio.wait_for(client.get_workflow_handle(QUEUE_ID).query("status"), 10)
    except Exception as e:  # noqa: BLE001
        report("queue", f"status query failed: {type(e).__name__}: {e}")
        return
    for wf_id, job in st["jobs"].items():
        if wf_id not in running:
            report("stale queue entry", f"{wf_id} is {job['stage']} in the queue but not running"
                                        f"{' (holds a slot)' if job['stage'] not in ('needs-info', 'needs-human') else ''}")
    working = sum(1 for wf_id, j in st["jobs"].items() if j["stage"] not in ("needs-info", "needs-human"))
    if working != st["working"]:
        report("queue", f"working count {st['working']} != {working} entries not waiting")
    untracked = [w for w in running if w.startswith("factory-job-") and w not in st["jobs"]]
    for w in untracked:
        report("untracked job", f"{w} runs but the queue doesn't track it (cli run, or a lost job_state)")


def git(*args: str) -> str:
    r = subprocess.run(["git", "-C", str(DATA / "repo"), *args], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def files(running: set[str]) -> None:
    print("Worktrees and branches (/data/repo):")
    if not (DATA / "repo" / ".git").exists():
        print("  no repo clone")
        return
    note = "" if not running else " (some may belong to the open workflows above)"
    wt_dir = DATA / "repo" / ".worktrees"
    on_disk = sorted(p.name for p in wt_dir.iterdir()) if wt_dir.is_dir() else []
    registered = {Path(line.split(maxsplit=1)[1]).name for line in git("worktree", "list", "--porcelain").splitlines()
                  if line.startswith("worktree ") and "/.worktrees/" in line}
    for name in on_disk:
        report("worktree", f".worktrees/{name}{'' if name in registered else ' (not registered with git)'}{note}")
    for name in sorted(registered - set(on_disk)):
        report("worktree", f"{name} registered with git but missing on disk (git worktree prune)")
    for b in git("branch", "--list", "factory/*", "--format=%(refname:short)").splitlines():
        report("branch", f"{b} left in the clone{note}")
    if git("status", "--porcelain", "--untracked-files=no"):
        report("dirty clone", "/data/repo main checkout has uncommitted changes")


def processes() -> None:
    print("Processes in the worker container:")
    me = os.getpid()
    zombies: dict[str, int] = {}
    for p in Path("/proc").iterdir():
        if not p.name.isdigit() or int(p.name) in (1, me, os.getppid()):
            continue
        try:
            cmd = (p / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace").strip()
            status = dict(l.split(":\t", 1) for l in (p / "status").read_text().splitlines() if ":\t" in l)
        except OSError:
            continue
        if status.get("State", "").startswith("Z"):
            zombies[status.get("Name", "?")] = zombies.get(status.get("Name", "?"), 0) + 1
        elif cmd and any(k in cmd for k in ("claude", "node ", "pnpm", "pytest", "checks.sh")):
            report("process", f"pid {p.name}: {cmd[:160]}")
    for name, n in sorted(zombies.items()):
        report("zombie process", f"{n} defunct {name}: subprocesses nobody reaped (PID 1 is the worker, not an init)")


async def main() -> None:
    try:
        client = await Client.connect(os.environ.get("TEMPORAL_ADDRESS", "temporal:7233"))
        running = await workflows(client)
        await queue(client, running)
    except Exception as e:  # noqa: BLE001
        print(f"  can't reach Temporal: {type(e).__name__}: {e}")
        running = set()
    for section in (lambda: files(running), processes if WORKER_UP else None):
        if section:
            before = found
            section()
            if found == before:
                print("  none")
    print(f"{found} finding(s)")


asyncio.run(main())
