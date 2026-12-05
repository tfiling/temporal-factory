---
type: acceptance-test
status: todo
created: 2026-12-03
tags: [acceptance, builder, gate, heartbeat]
related: "[[Builder Stop hook]]"
---

# Acceptance test: long-running checks and the 30-min cap

Checks three things:
- The builder survives a long checks run: it heartbeats past the 3-min `heartbeat_timeout`.
- The gate passes that run.
- A run over `CHECKS_CAP` (30 min) escalates the job instead of failing or retrying it.

Feature: [[Builder Stop hook]] (`factory/activities/checks_watch.py`, `_run_agent` and `run_builder` in `factory/activities/agents.py`, and the `TIMEOUT` branch in `factory/workflows/steps/build.py`).

## How the feature works (what this test relies on)
- **Two ways a checks run gets watched:**
  - **Builder's Bash.** A `PreToolUse(Bash)` hook fires when the command contains `FACTORY_CHECKS_CMD` **verbatim**. Within 15 s it finds the process under the worker by cmdline and the job's worktree (cwd), then watches it.
  - **Stop hook.** On the builder's stop, the hook runs the checks itself and watches them. The first stop is blocked if the checks fail; a second stop (`stop_hook_active`) goes through.
- **While watched:** the activity heartbeats every 30 s with detail `checks running <m>m<s>s`.
- **Bash timeout:** the builder roles get `BASH_DEFAULT_TIMEOUT_MS` and `BASH_MAX_TIMEOUT_MS` set to 31 min.
- **The cap is per checks run**, timed from when the watch finds the process. At 30:00–30:30 the watch does three things:
  - kills the process tree,
  - cancels the SDK query loop,
  - makes `run_builder` **complete** with `BuildResult(status="TIMEOUT")`. The job then escalates (`wait_for_human`) with the reason `The build stopped: The checks ran over 30 min in round <N>.` and never hands off.

## Setup
- The stack runs from the build under test (`docker compose up -d --build`), with no other workflows running.
- Use a small, clearly buildable test issue (e.g. "add a `--version` flag") with the `factory` label. Use a fresh issue for each scenario.
- Set the checks command with `FACTORY_CHECKS_CMD` in `.env`, then restart the worker (`docker compose up -d worker`).
- Watch with `docker compose logs -f worker` and the Temporal UI (:8080) for the job's workflow, focusing on the `run_builder` activity.
- Process list during a run: `docker compose exec worker ps -eo pid,etime,args | grep -E 'sleep|checks'`.

## A. 10-min checks pass
`FACTORY_CHECKS_CMD="sleep 600 && bash /app/checks.sh"`

1. Start the job: `docker compose run --rm worker python -m factory.cli run <issue>`.
2. When the builder runs the checks through Bash, `sleep 600` appears in the process list. Check:
   - The builder's Bash command contains the exact `FACTORY_CHECKS_CMD` string.
   - The worker log has **no** `checks watch: no checks process found` warning.
   - In the UI, `run_builder` stays **Running** past 3 min, and its heartbeat detail advances (`checks running 3m30s`, `4m0s`, …).
   - `run_builder` stays on attempt **1**.
3. When the builder stops, the Stop hook runs the checks again (another ~10 min). Same checks as step 2.
4. The gate (`run_gate`) runs the checks a third time and passes; `round-1/checks.md` says `passed`.

**Pass:**
- `run_builder` completes `READY` on a single attempt, with no `heartbeat timeout` in the workflow history.
- The job goes on to review.
- Note: the builder session alone takes about 20 min of checks plus build time, so it must stay under the builder activity's 60-min `start_to_close_timeout`. If the builder reruns the checks a third time, that limit is the risk, not the feature.

## B. Checks over 30 min escalate
`FACTORY_CHECKS_CMD="sleep 2000 && bash /app/checks.sh"` (~33 min)

1. Start the job on a fresh issue.
2. Up to 30 min, `run_builder` heartbeats as in A.
3. At 30:00–30:30 after `sleep 2000` started:
   - `sleep 2000` and its `bash` parent are gone from the process list,
   - the CLI session ends,
   - `run_builder` **completes** (not failed or timed out) with `status: TIMEOUT`.

**Pass:**
- The job escalates:
  - the stage is `needs-human`, and the issue gets `factory:needs-human`,
  - the escalation comment says `The build stopped: The checks ran over 30 min in round 1.`,
  - there's no PR yet, because it opens only after the gate.
- `run_builder` ran exactly once, the workflow is **not** FAILED, and the queue does **not** restart the job.
- No `run_gate` ran for round 1, and no orphan `sleep` or checks processes are left.
- **Repeat B with a `factory:quick-fix` issue:**
  - the TIMEOUT waits for a human and does **not** hand off to implement;
  - a reject from there still moves the issue to implement (`reject_to`).
- **Which path was capped:** the test covers the Bash path whenever the builder runs the checks first. If it skipped them, the Stop hook path was capped instead, which is also valid. Record which path ran, from the log or the session transcript.

## C. Stop hook nudges once on failing checks (optional, quick)
`FACTORY_CHECKS_CMD="bash /app/checks.sh && test -f .factory-ok"`. This fails unless the builder creates `.factory-ok`, which the issue doesn't mention.

**Pass:**
- The first stop is blocked with `The checks fail in your worktree (exit 1); …` and the last 40 lines.
- The builder either fixes it or writes `STATUS: BLOCKED`.
- The second stop goes through. There's no loop, and the gate decides.

## Gaps that may need more work
Found while aligning the docs after [[Builder Stop hook]] (`status: pending acceptance test`). They aren't failures of this test. Note what a run shows, and turn each one into a task or a `Known limitations/` note if it matters.

- **Gate over 30 min isn't escalated.** `run_gate` (`factory/activities/gate.py:41`) runs the checks with no watch. A gate run past `CHECKS_CAP` hits `GATE`'s timeout and is retried once, then the workflow **fails** instead of escalating, so the queue restarts the job. The checks process may also be left running. This existed before, but the 30-min cap makes it visible. To see it: a checks command that is fast in the builder but slow in the gate.
- **A timed-out session is lost.** On `TIMEOUT`, `run_builder` (`factory/activities/agents.py:126`) returns an empty `AgentResult()`. The session's cost isn't added to the job (check the job cost after B), and its session id isn't kept, so a round after human feedback resumes the previous session.

## Cleanup
Remove `FACTORY_CHECKS_CMD` from `.env`, restart the worker, and close or unlabel the test issues.
