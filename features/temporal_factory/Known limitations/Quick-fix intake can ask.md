---
type: known-limitation
status: open
created: 2026-12-06
tags: [quick-fix, intake]
---

# Quick-fix intake can ask

[[Quick-fix]] says its intake never asks the author. Only the prompt makes that so: the flow calls the shared `intake()` step (`factory/workflows/quick_fix.py:39`, `steps/intake.py:31-46`). If the agent returns NEEDS-INFO, the quick-fix job waits in needs-info with the 🟡 label, which the [[Issue lifecycle]] has no state for in quick-fix. `replied` and `reject` then behave as in implement. A reject there ends the job instead of moving it to implement.

Fix: in quick-fix, treat NEEDS-INFO as "not a quick fix" and hand off to implement, or have `intake()` reject the verdict when the flow doesn't allow asking.
