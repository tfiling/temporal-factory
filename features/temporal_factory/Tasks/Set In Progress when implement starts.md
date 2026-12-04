---
status: todo
created: 2026-12-05
tags: [linear, tracker, implement]
related: "[[Issue lifecycle]]"
---

When the implement workflow starts for an issue (queue or `cli run`), set the tracker issue status Todo → **In Progress**, so `impl` → `implActive` in [[Issue lifecycle]]. Today only the Linear GitHub integration does it, when the draft PR opens.

- Add `set_in_progress(number)` (name TBD) to the `Tracker` protocol (`factory/activities/trackers/__init__.py`); GitHub tracker: no-op (issues are only open/closed).
- Linear: look up the team's workflow state of type `started` named "In Progress" (`team { states { nodes { id name type } } }`), cache it like `_team`, then `issueUpdate(input: { stateId })`. Consider a config key for the state name.
- Call it from `implement.py` right after `setup_job` (or inside `setup_job`); skip if the issue is already started (e.g. after a quick-fix hand-off, `movedIP`).
- Reverses the design note in `trackers/linear.py:4` ("factory never changes workflow states"): update it, `Pipeline flow.md` and [[Issue lifecycle#Assumptions]].
