---
type: task
status: todo
created: 2026-12-06
tags: [rejection, cli, queue, operator-scripts]
related: "[[Human actions]]"
---

# Abandon a stuck job

Insights collected while planning the operator scripts ([[cli_wrapper_scripts]]). The abandon action was taken out of that plan's scope, to be designed together with the other rejection flows in this folder.

## Problem
To stop a stuck job today, the operator terminates it in the Temporal UI. Termination isn't a flow exception, so the job sends the queue no terminal `job_state`: its entry stays in the queue's `jobs` for good, blocks the issue (one-job guard) and holds a concurrency slot until the queue restarts. The flow and `needs-*` labels stay on the issue. See [[One job per issue guard]].

| Action | State | How today | Footgun | Source |
|---|---|---|---|---|
| Abandon a stuck job | any | terminate in the Temporal UI | the queue entry stays (blocks the issue, holds a slot); the labels stay on the issue | [[One job per issue guard]], `queue.py` `job_state` |

## Proposed design (from the plan)
- **`cli abandon <issue> [--flow X]`**: reason on stdin (required). Refuses when the run isn't RUNNING. Terminates the run with the reason. Signals the queue `job_state(JobState(issue, Stage.FAILED, workflow_id, cost))`; ignores a missing queue. Removes the flow and `needs-*` labels with `get_tracker(cfg).edit_labels`.
- **`scripts/job/abandon.sh <issue>`**: confirms (`--yes` skips), runs `cli abandon`, then prints the tracker follow-up: close or cancel the issue, close a PR left open.
- **Issue lifecycle**: an `abandoned` terminal state (labels removed, Linear status unchanged, PR untouched), reached by 👨‍💻 abandon from any non-terminal state. The "close or cancel the issue" human action ([[Human actions]]) then applies to it as well.

## Verified facts
- The queue keys `jobs` by `workflow_id` (`factory/workflows/queue.py` `job_state`), so a terminal `job_state` carrying the workflow id clears the entry on GitHub and Linear (`BAR-12`) alike. `JobState.issue` being an `int` doesn't matter.
- The queue starts runs with `ALLOW_DUPLICATE_FAILED_ONLY`, so once the entry is cleared, relabeling the issue starts a new run (a terminated run counts as failed).
- Jobs are child workflows with `ParentClosePolicy.ABANDON`, so terminating the queue doesn't stop them ([[Temporal setup decisions]]).

## Open questions
- Should abandon end with the same labels as rejected, or keep them so the issue shows it was worked on?
- Is abandon a kind of rejection (the operator rejects the run, not the issue), and should it share the [[Quick-fix escalation to implement]] or reject code paths?
- Should the queue detect terminated children itself (for example, by describing its open entries on each poll) instead of relying on the CLI?

## When implemented
- Tests: the Temporal test-env pattern in `tests/test_queue_workflow.py`: abandon clears the queue entry.
- Docs: [[One job per issue guard]] (now cleared by abandon); `/align-temporal-setup-decisions scoped` (terminate path); add `cli abandon` to the docs-maintenance skill checks, as in [[cli_wrapper_scripts]] B5.
- Live check (add to [[Operator scripts acceptance]]): after abandon, `queue-status` no longer lists the job and the issue has no factory labels; relabeling starts a new run.
