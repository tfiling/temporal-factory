"""ChecksWatch, the builder hooks and the TIMEOUT path (no Claude; fake checks commands)."""

import asyncio
import os
import subprocess

import pytest
from temporalio.testing import ActivityEnvironment

from factory.activities import agents
from factory.activities.checks_watch import (ChecksTimeout, ChecksWatch, alive, bash_env, builder_hooks,
                                             find_checks_process)
from factory.core.models import AgentRequest, AgentResult, FlowName, Job


def make_watch(tmp_path, cmd="sleep 30", owner=None, cap=60.0, beats=None):
    return ChecksWatch(str(tmp_path), cmd, 2, owner, cap=cap, interval=0.1, probe_seconds=1.0,
                       heartbeat=(beats.append if beats is not None else lambda *_: None))


async def test_heartbeats_while_alive_and_stops_on_exit(tmp_path):
    beats = []
    w = make_watch(tmp_path, beats=beats)
    proc = await asyncio.create_subprocess_exec("sleep", "0.5")
    await asyncio.wait_for(w.watch_pid(proc.pid), 3)
    await proc.wait()
    assert len(beats) >= 2 and beats[0].startswith("checks running") and not w.overrun


async def test_cap_kills_group_and_cancels_owner(tmp_path):
    owner = asyncio.create_task(asyncio.sleep(30))
    w = make_watch(tmp_path, owner=owner, cap=0.3)
    proc = await asyncio.create_subprocess_exec("bash", "-c", "sleep 30 & wait", start_new_session=True)
    await asyncio.wait_for(w.watch_pid(proc.pid), 3)
    await asyncio.wait_for(proc.wait(), 3)
    await asyncio.sleep(0)
    assert "round 2" in w.overrun and owner.cancelled()


async def test_probe_matches_cmdline_and_cwd(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    other = subprocess.Popen(["bash", "-c", "sleep 31; true"], cwd=b)
    mine = subprocess.Popen(["bash", "-c", "sleep 31; true"], cwd=a)
    try:
        await asyncio.sleep(0.2)
        assert find_checks_process("sleep 31", str(a)) == mine.pid
        assert find_checks_process("sleep 31", str(tmp_path)) is None
    finally:
        other.kill(), mine.kill(), other.wait(), mine.wait()


async def test_probe_gives_up_when_nothing_matches(tmp_path):
    w = make_watch(tmp_path, cmd="no-such-checks")
    await asyncio.wait_for(w.watch_probe(), 3)
    assert not w.overrun


@pytest.mark.parametrize("cmd,decision", [("true", None), ("echo boom; exit 3", "block")])
async def test_stop_hook(tmp_path, cmd, decision):
    hook = builder_hooks(make_watch(tmp_path, cmd=cmd))["Stop"][0].hooks[0]
    out = await hook({"stop_hook_active": False}, None, {"signal": None})
    assert out.get("decision") == decision
    if decision:
        assert "exit 3" in out["reason"] and "boom" in out["reason"]


async def test_stop_hook_active_skips_the_run(tmp_path):
    hook = builder_hooks(make_watch(tmp_path, cmd=f"touch {tmp_path}/ran"))["Stop"][0].hooks[0]
    assert await hook({"stop_hook_active": True}, None, {"signal": None}) == {}
    assert not (tmp_path / "ran").exists()


async def test_pre_tool_use_watches_only_the_checks(tmp_path):
    w = make_watch(tmp_path, cmd="bash /app/checks.sh")
    matcher = builder_hooks(w)["PreToolUse"][0]
    assert matcher.matcher == "Bash"
    assert await matcher.hooks[0]({"tool_input": {"command": "ls"}}, None, {"signal": None}) == {}
    assert not w._tasks
    assert await matcher.hooks[0]({"tool_input": {"command": "cd /w && bash /app/checks.sh"}},
                                  None, {"signal": None}) == {}
    assert len(w._tasks) == 1
    w.close()


def test_bash_env_outlives_the_cap():
    assert int(bash_env()["BASH_MAX_TIMEOUT_MS"]) > 30 * 60 * 1000


async def test_run_builder_returns_timeout(monkeypatch, tmp_path):
    async def run_agent(_req):
        raise ChecksTimeout("The checks ran over 30 min in round 1.")
    monkeypatch.setattr(agents, "_run_agent", run_agent)
    job = Job("j", 5, "T", str(tmp_path), "/r", "/w", "factory/j", "main", FlowName.IMPLEMENT)
    res = await ActivityEnvironment().run(agents.run_builder, AgentRequest(job, "builder", "m"))
    assert res.status == "TIMEOUT" and "30 min" in res.blocked


@pytest.mark.parametrize("role,hooked", [("builder", True), ("quick-fix-builder", True),
                                         ("reviewer-code", False), ("spec-writer", False)])
async def test_only_builders_get_hooks_and_env(monkeypatch, tmp_path, role, hooked):
    seen = {}

    async def fake_query(prompt, options):
        seen["opts"] = options
        yield agents.ResultMessage(subtype="success", duration_ms=0, duration_api_ms=0, is_error=False,
                                   num_turns=1, session_id="s", total_cost_usd=0.0, result="ok")
    monkeypatch.setattr(agents, "query", fake_query)
    job = Job("j", 5, "T", str(tmp_path), "/r", str(tmp_path), "factory/j", "main", FlowName.IMPLEMENT)
    await ActivityEnvironment().run(agents._run_agent, AgentRequest(job, role, "m", model="haiku"))
    assert bool(seen["opts"].hooks) == hooked and bool(seen["opts"].env) == hooked


async def test_overrun_cancellation_becomes_checks_timeout(monkeypatch, tmp_path):
    async def fake_query(prompt, options):
        watch = options.hooks["Stop"][0].hooks[0].__closure__[0].cell_contents
        watch.overrun = "over"
        asyncio.current_task().cancel()
        await asyncio.sleep(1)
        yield None
    monkeypatch.setattr(agents, "query", fake_query)
    job = Job("j", 5, "T", str(tmp_path), "/r", str(tmp_path), "factory/j", "main", FlowName.IMPLEMENT)
    with pytest.raises(ChecksTimeout, match="over"):
        await ActivityEnvironment().run(agents._run_agent, AgentRequest(job, "builder", "m", model="haiku"))


def test_alive_false_for_missing_pid():
    assert not alive(2 ** 22 + 1) and alive(os.getpid())
