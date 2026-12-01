---
type: task
status: done
created: 2026-11-27
tags: [bug, queue, cli, investigate]
related: "[[One job per issue guard]]"
---

# CLI reply leaves queue stage stale

## TL;DR (2026-12-01)
- **Confirmed.** A queue-started job resumed with `cli replied` stays `needs-info` in the queue, holds no slot, and the queue starts another job beside it: with `concurrency: 1`, two builders ran at once.
- **Second bug found (same area):** `wf.replied` is a latched flag that is never cleared before a wait. A duplicate `author_replied` (queue relay + `cli replied`, or two queue relays) that arrives after the first is consumed makes the *next* needs-info round resume at once, with no reply: one wasted intake run, a question the author never got to answer, and the `needs-info` label is added then removed.
- **Fixed 2026-12-01** (see Implementation). Regression tests: `tests/test_queue_cli_reply.py`.

## Original suspicion
`wait_for_author` (`factory/flows/steps/intake.py`) calls `wf.notify()` when the job enters `needs-info`, but not after the author replies. When the queue relays the reply, it sets the job's entry to `resuming` itself (`factory/flows/queue.py`). When the reply is sent with `factory.cli replied <issue>`, nothing updates the queue.

## Finding 1: CLI reply leaves the queue entry `needs-info` (confirmed)

### Mechanism (code as of b075b3e)
- `FactoryWorkflow.notify` (`factory/flows/base.py`) is the only way a child updates the queue's `self.jobs`. It is a no-op without a parent (CLI-started jobs never report).
- Notify points in `implement`: entering `needs-info` (`steps/intake.py:wait_for_author`), entering `needs-human` and resuming to `build` after human feedback (`steps/human.py:wait_for_human`), and the terminal stage or FAILED (`base.py:reporting`). Nothing after an author reply.
- Queue relay path (`queue.py` run loop): only when `issue.needs_info and issue.replied and _working() < concurrency`; it signals `author_replied` and writes `RESUMING` into `self.jobs` itself, so the slot is counted.
- CLI path (`cli.py`, `replied`): signals `author_replied` straight to `factory-job-<key>`. No concurrency check, no queue update. The child runs `restart_intake` (clears the `needs-info` label), then intake, spec, build... while the queue entry stays `NEEDS_INFO`, which is in `WAITING`, so `_working()` doesn't count it.
- The queue's own relay also won't fire afterwards: `restart_intake` removed the label, so `issue.needs_info` is False. The entry stays stale until the job's next notify (needs-info again, needs-human, or terminal).

### Repro (`test_cli_reply_to_a_queue_job_leaves_it_waiting_in_the_queue`)
Concurrency 1, issue #1's first intake says NEEDS-INFO; the snapshot never reports a reply, so only the "CLI" (a direct signal) resumes it. Builders block on an event so overlap is observable.
```
queue while #1 builds after a CLI reply: {'jobs': {'factory-job-1': {'stage': 'needs-info', ...}}, 'working': 0}
queue after #2 arrives: {'jobs': {'factory-job-1': {'stage': 'needs-info'}, 'factory-job-2': {'stage': 'starting'}}, 'working': 1}
concurrent builders: 2   (cap is 1)
```

### Impact
- Over the cap: every CLI reply to a queue job frees a phantom slot for the job's whole remaining run (intake → merge, or until needs-human). With several CLI replies the overshoot adds up.
- `queue-status` shows `needs-info` for a running job.
- Not affected: CLI-started jobs (no parent, never tracked: [[One job per issue guard]]); the queue relay path.

### Side observation: the queue's stage is coarse by design
The queue only learns stages at notify points, so even on the happy path `queue-status` shows `starting` for a new job until its first wait or end, and `resuming` (after a queue relay) through intake, spec, build and review. The stage there really means working vs waiting. So the "wrong stage" part of this bug is cosmetic; the slot accounting is the real harm.

## Finding 2: duplicate reply skips the next wait (confirmed)

### Mechanism
- `author_replied` sets `wf.replied = True` at any time (`base.py`). `wait_for_author` clears it only after its `wait_condition` returns, then runs `restart_intake`.
- A second `author_replied` that lands after that clear (during `restart_intake`, intake, or any later stage) stays latched. On the next NEEDS-INFO, `wait_for_author` posts the question, adds the label, and `wait_condition` returns at once: `restart_intake` removes the label and intake runs again with no new info.
- Sources of a duplicate:
  - The operator runs `cli replied` after the queue already relayed (the author commented, so the queue saw `replied`). Likely in practice.
  - The queue relays twice: its relay condition doesn't skip a job already `RESUMING`, so a poll (or `poke`) before `restart_intake` removes the label signals again. Small window (one tracker call), real poll is 60 s.
  - `cli replied` sent while the job isn't waiting at all (e.g. while building): latched until the next needs-info.
- Same latching as `rejection` / `feedback` ([[Reject timing]]), but there the late action is at least what the operator asked for; here the effect is a skipped question.

### Repro (`test_a_second_reply_signal_during_restart_skips_the_next_wait`)
No queue. Intake says NEEDS-INFO twice. One real reply, then a duplicate while `restart_intake` runs.
```
after duplicate reply: stage 'merging', waits: 2, intakes: 3, restarts: 2
```
Expected: `restarts: 1`, `intakes: 2`, job waiting in `needs-info`.

### Impact
One extra intake agent run (cost), a factory question posted that the author never got to answer before the job moved on, and label churn. Self-limiting: the third intake, if still NEEDS-INFO, waits properly.

## Fix plan (implemented, see Implementation)
1. **Finding 1:** in `wait_for_author`, after the wait (before or after `restart_intake`), set `wf.stage = Stage.INTAKE` and `await wf.notify()`. Gate it: `if workflow.patched("notify-on-author-reply"):`.
   - Why the gate: `notify` adds a `SignalExternalWorkflowExecution` command (only for queue children; parentless runs issue none). A queue child that resumed before the deploy and is still running replays its history on the new worker and would hit a nondeterminism error. Runs still waiting in needs-info are safe either way (the new command comes after the wait). Rule in `factory/flows/CLAUDE.md`.
   - Remaining gap: the CLI bypasses the cap, so a CLI reply when the queue is full still runs one over the cap; with the notify, the queue at least stops starting new jobs until it's back under. Acceptable for a manual override; document it in the Implement flow note.
   - Placement: notify before `restart_intake` updates the queue a little sooner; after it means the label is already gone. Either is fine; the queue's own `RESUMING` write becomes redundant but harmless.
2. **Finding 2:** clear stale replies before asking: `wf.replied = False` at the start of `wait_for_author` (before `comment_issue`). A reply that arrives while the question is being posted is still kept. Changes which branch a replaying run takes only if it had a stale `replied`, so put it under the same or its own `patched` gate. Optionally also make the queue skip relaying to a job it already marked `RESUMING`.
3. Turn the repro tests into regression tests (assertions already describe the correct behavior). Consider a `Replayer` test with a history recorded on the old code to check the `patched` gate.
4. Docs: `Flows/Implement.md` (notify after reply; CLI reply ignores the cap), `Pipeline flow.md` line on notify points ("after an author reply the queue marks the job `resuming` itself").

## Implementation (2026-12-01)
Both in `factory/flows/steps/intake.py:wait_for_author`:
- `patched("clear-stale-reply")`: `wf.replied = False` before the question is posted.
- `patched("notify-on-author-reply")`: after `restart_intake`, `wf.stage = INTAKE` and `wf.notify()`.

Not done: the optional queue change (skip relaying to a `RESUMING` job). A duplicate that arrives before the next question is now discarded; one that arrives after it is indistinguishable from a real reply.

A run whose replay passes the start of `wait_for_author` without the marker memoizes `clear-stale-reply` as False, so it keeps the old latching behavior for later rounds too.

CLI cap bypass recorded in [[CLI reply bypasses the cap]]. Docs updated: `Flows/Implement.md`, `Pipeline flow.md`.

Verification:
- Replay: histories of queue-child runs recorded on the old code (waiting in needs-info, resumed mid-build, merged, stale duplicate reply) all replay on the new code with `Replayer`. One-off scripts in the session scratchpad, not committed.
- Full suite: 110 passed, with `FACTORY_CONFIG` pointing at a copy of `config.json` using the github tracker.
- Unrelated, pre-existing: the committed `config.json` has `tracker.kind: linear` with no `team`, so plain `scripts/test.sh` fails (2 collection errors, 9 failures in `test_units.py` without those two files, same without this fix).

## Log
- 2026-12-01: read `intake.py`, `human.py`, `base.py`, `queue.py`, `cli.py`; wrote `tests/test_queue_cli_reply.py`; both findings reproduced with `scripts/test.sh tests/test_queue_cli_reply.py -s`.
