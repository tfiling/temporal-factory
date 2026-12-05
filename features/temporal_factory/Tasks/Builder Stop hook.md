---
type: task
status: pending acceptance test
created: 2026-12-02
tags:
  - builder
  - gate
  - agents
  - activities
  - heartbeat
---

# Builder Stop hook and checks heartbeat

Two problems share one fix:
1. **No Stop hook.** v2's builder Stop hook (`gate --hook` in `examples/software-factory-claude-code-v2/factory/bin/gate`) was never ported. A builder that stops while the checks still fail costs a full round (gate FAIL, then a new build). (Was a known limitation, deleted when this was done.)
2. **Long checks runs and the heartbeat.** Agent activities have `heartbeat_timeout=3min` (`workflows/options.py`) and heartbeat only when the SDK yields a message. Nothing arrives while a checks run of, say, 10 min is in progress, whether the Stop hook or the builder's own Bash call runs it. Temporal then times the builder out and reruns it from scratch.

## Flow
1. A checks run starts in the builder's session, in either of two ways:
   - **Stop hook.** The builder tries to finish, and our Stop callback starts the checks command in the worktree.
   - **Builder's Bash.** The builder runs the checks command through its Bash tool, as its prompt says. A `PreToolUse` callback on `Bash` sees the checks command in `tool_input.command`.
2. Either way, the activity starts a **heartbeat job** for that run: an `asyncio` task on the activity's event loop. A thread or process isn't needed, because the activity is async and the hook callbacks run in it. A task created there keeps the activity context, so `activity.heartbeat()` works.
3. Every 30 s the job checks that the test process is alive. If it is, the job calls `activity.heartbeat()` with a small detail (`"checks running 4m30s"`). Once the process exits, the job ends.
4. If the run passes **30 min**, the job kills the test process group and **stops the builder**: `run_builder` returns `TIMEOUT`, which escalates without a rerun (see "Cap" below).

## Finding the test process
- **Stop hook run:** our callback starts it (`asyncio.create_subprocess_exec("bash", "-c", cfg.checks_cmd, cwd=job.worktree, start_new_session=True)`), so the job already holds the process.
- **Bash run:** Claude Code starts it after `PreToolUse` returns, so the job has to find it. For up to ~15 s, it scans `/proc` (the container is Linux, so no `psutil` dependency) for a descendant of the worker process (`os.getpid()`; the Claude CLI is its child) that meets both conditions:
  - its `cmdline` contains the checks command,
  - its `cwd` is the job's worktree. This tells jobs apart, since one agents worker runs several jobs' builders at once.
  
  If no process is found, log it and end the job; the 3-min timeout then applies as today.
- The job's lifetime is the **process's** lifetime, not the tool call's. So a run the builder sends to the background is still watched, and `PostToolUse` doesn't need a hook.
- Put this in one helper (`ChecksWatch`, in `agents.py` or a new `activities/checks_watch.py`), given either a known process or a "find by cmdline+cwd" probe.

## Stop hook (v2 behaviour)
- Applies to `builder` and `quick-fix-builder` only, as an in-process SDK callback: `hooks={"Stop": [HookMatcher(hooks=[...], timeout=CAP + 60s)]}`. The SDK's default hook timeout is **60 s**.
- `stop_hook_active` set → `{}` (one nudge per stop; the gate decides).
- Run the checks under `ChecksWatch`:
  - Exit 0 → `{}`.
  - Non-zero exit → `{"decision": "block", "reason": "<the checks fail in your worktree (exit N); the gate will reject this build. Fix it, or write STATUS: BLOCKED in build.md if you can't.> + last 40 lines"}`.
- Checks only; protected paths stay the gate's job, as in v2.
- A callback that raises counts as no decision on Stop, so the stop goes through and the gate decides.

## Cap: 30 min, then stop the builder without retry
- `CHECKS_CAP = 30 min`, shared with the gate's `start_to_close_timeout` (`GATE` in `workflows/options.py`) through one constant.
- On the cap, `ChecksWatch` does three things:
  - kills the process tree (its group, or its descendants when it shares the worker's group),
  - records why ("checks ran over 30 min in round N"),
  - cancels the task running the SDK `query` loop. `_run_agent` saves `asyncio.current_task()` for this, and cancelling it shuts down the CLI.
- `_run_agent` catches that `CancelledError` only when the watch recorded an overrun; a Temporal cancellation still propagates. It raises a dedicated `ChecksTimeout`. `run_builder` turns that into `BuildResult(status="TIMEOUT", blocked=<why>)`.
- `build_round` (`workflows/steps/build.py`) maps `TIMEOUT` to `("escalate", "", why)`, giving `needs-human` with the reason posted. That's the existing escalate path, with no `hand_off_to` (implement would run the same slow checks).
- **Decided (2026-12-02):** escalate through `TIMEOUT`. **Why not a raw non-retryable `ApplicationError`:**
  - The workflow would end FAILED, not escalated.
  - The queue then starts the job again from scratch, because the id is reusable after a failure and the issue still has the label (seen in [[Missing agent output file fails the job]]).
  - So each attempt costs 30+ minutes, again and again. A return value also follows the rule that expected outcomes aren't exceptions.

## Claude Code's Bash timeout
Claude Code's Bash tool stops a command after 2 min by default and caps it at 10 min, so a 10-minute checks run would be cut off before the heartbeat job matters. For the builder roles, set `env={"BASH_DEFAULT_TIMEOUT_MS": ..., "BASH_MAX_TIMEOUT_MS": ...}` in `ClaudeAgentOptions` to `CAP + 60s`, so our cap always fires first.

## Tests (no Claude; fake checks commands)
- `ChecksWatch` heartbeats while a slow process lives, stops when it exits, and on the cap kills the process group and records the overrun.
- The `/proc` probe finds the right process by cmdline + cwd, ignores another worktree's run, and gives up cleanly when nothing matches.
- Stop callback: pass → `{}`; fail → block with tail; `stop_hook_active` → `{}` and no run.
- `PreToolUse` callback: a non-checks command → no watch; the checks command → watch started; the callback returns `{}` either way.
- `run_builder` returns `TIMEOUT` on an overrun; `build_round` escalates on `TIMEOUT`.
- Only builder roles get the hooks and the Bash env.
- One manual run with a `sleep 300` checks command, to confirm heartbeats keep the activity alive past 3 min.

## Docs (same change)
- `Workflows/Implement.md` and `Workflows/Quick-fix.md`: the builder step (Stop hook, checks heartbeat, TIMEOUT → escalate).
- `Pipeline flow.md`: the `build_round` row (new escalation cause).
- `factory/activities/CLAUDE.md`, if it lists agent behaviours.
- The builder prompts' "Test" sections: the hook is a backstop, and a checks run over 30 min stops the build.
- ~~Delete the `Known limitations/Builder Stop hook` note and its line in `Known limitations/README.md`.~~ Done.

## Done (2026-12-02)
- `factory/activities/checks_watch.py` (`ChecksWatch`, `builder_hooks`, `bash_env`); `CHECKS_CAP` lives in `core/models.py`.
- Tests: `tests/test_checks_watch.py`, plus TIMEOUT cases in the implement and quick-fix flow tests.
- Quick-fix: a TIMEOUT waits for a human; a reject there still moves the issue to implement (existing `reject_to`).
- **Still to do:** the acceptance test [[Long-running checks and the 30-min cap]] (replaces the manual `sleep 300` run).
