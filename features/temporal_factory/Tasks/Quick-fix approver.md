---
type: task
status: todo
created: 2026-12-02
tags: [quick-fix, agents, prompts]
related: "[[Quick-fix]]"
---

# Quick-fix approver

Give the quick-fix flow its own approver role and prompt (`quick-fix-approver`, `factory/prompts/quick-fix-approver.md`), as it already has `quick-fix-intake` and `quick-fix-builder`.

## Why
Quick-fix runs the shared `approver` (`factory/prompts/approver.md`). A quick fix has no `spec.md` (`prepare(..., write_spec=False)` in `factory/workflows/quick_fix.py`). The prompt's "Read" section has a no-spec fallback (use `issue.md` and `intake.md`'s `## Acceptance criteria`), but its "Decide" section still judges against the spec only:
- "Every acceptance criterion in the spec is met" (`approver.md:34`)
- "rests on a spec Assumption" (`approver.md:47`)

## Notes
- Add the role to `config.json` `roles`, pass it from `QuickFixWorkflow` (the approve step in `steps/ship.py` would need a `role` parameter, like `intake` and `build_rounds`), and update `Workflows/Quick-fix.md` and `Pipeline flow.md`.
- Drop the no-spec fallback from `approver.md` once the quick-fix approver has its own prompt.
