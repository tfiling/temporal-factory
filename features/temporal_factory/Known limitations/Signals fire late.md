---
type: known-limitation
status: open
created: 2026-12-06
tags: [signals, cli, human]
---

# Signals fire late

`human_feedback`, `reject` and `pr_merged` set workflow state that nothing clears (`factory/workflows/base.py:44-58`). Sent outside the wait they're meant for, they sit there and take effect at the job's next wait:
- `pr_merged` early: the next `wait_for_human` returns merged (`steps/human.py:22`), so a job is marked merged though its PR isn't.
- `reject` early: the next needs-info or needs-human wait ends the job.
- `human_feedback` early: the next escalation returns at once and rebuilds, so no human sees it.

`author_replied` is not affected: intake clears it at each wait (`steps/intake.py:33,42`).

The CLI refuses `feedback`, `reject`, `merged` and `replied` outside their stages (`factory/cli.py` `WAITING_FOR`). A signal sent from the Temporal UI or SDK bypasses every check; the full fix is to clear these signals when a wait begins, or to have the handlers reject signals that arrive outside their stage.
