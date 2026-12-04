---
type: task
status: todo
created: 2026-11-28
tags: [bug, agents, activities, retry]
related: "[[Linear issue tracker]]"
---

# Missing agent output file fails the job

## What happened
In the Linear acceptance test (BAR-5, run `01a22160…`, 2026-11-28 09:32 UTC), review round 2's UX reviewer resumed its round-1 session. It reviewed only the diff since round 1 and replied `VERDICT: PASS` in chat. It wrote no `round-2/review-ux.md` ("I wrote no `review-ux.md` file").
- `run_reviewer` (`factory/activities/agents.py`) raises a **non-retryable** `ApplicationError` when the file's first line isn't a verdict, so the whole `implement` run failed after $3.7 of work.
- The queue then restarted the job from scratch, because the id is reusable after a failure and the issue was still labeled. That rerun posted a second intake comment on the issue.

## Fix
- When an agent's output file is missing or has no valid header, resume the **same session** (`resume=result.session_id`) once, with a short nudge: "You didn't write `<file>` (first line must be `<header>`). Write it now." Only fail if it's still missing after that. This is cheaper than rerunning the agent, and the agent keeps its context.
- Apply it to every agent with a required file: `run_intake` (`intake.md`), `run_spec_writer` (`spec.md`), `run_reviewer` (`review-<lens>.md`), `run_approver` (`decision.md`) and `run_builder` (`build.md`). Use one helper in `agents.py`.
- Keep the error non-retryable for a file that **exists but has a bad value** (e.g. `DECISION: MAYBE`), or decide to nudge for that too.
- The change stays inside the activities. Add tests with a fake `query` (file missing → nudge → file written → success; still missing → non-retryable).
- Maybe: also reword the reviewer prompts' last step ("Write the file **before** you reply").
