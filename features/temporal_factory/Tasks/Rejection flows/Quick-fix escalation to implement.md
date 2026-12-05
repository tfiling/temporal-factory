---
type: task
status: done
created: 2026-12-01
tags: [quick-fix, rejection, human]
related: "[[Quick-fix]]"
---

# Quick-fix escalation to implement

What a human does with an escalated quick fix, and how a reject moves the issue to `implement` on a clean slate.

## Decision
- **2026-12-01:** there is no hand-off signal from `needs-human`. A human who reviews an escalated quick fix does one of two things:
  - **Simple comments: fix it by hand and merge.** Push to the job branch (or edit on GitHub), merge the PR, then run `cli merged <issue> --flow quick-fix`.
  - **Complex comments: it isn't a quick fix, so reject it** with `echo "why" | cli reject <issue> --flow quick-fix`.
- **2026-12-02:** a quick-fix reject means "not a quick fix", not "don't build this". It runs a dedicated rejection flow that moves the issue to `implement` on a clean slate ([[Quick-fix#Rejection]]).

`feedback` (`echo "text" | cli feedback <issue> --flow quick-fix`) also still works: it gives the builder another round with a fresh budget. If those rounds run out or it blocks, the quick fix hands off to `implement` by itself ([[Quick-fix#Mid-build hand-off]]).

## When a quick fix escalates
`wait_for_human` (`factory/workflows/steps/human.py`) handles every quick-fix escalation except the two cases that hand off to `implement` (builder BLOCKED, rounds exhausted):
- **The approver answers ESCALATE.** The approver runs only after a PR exists and the reviews pass.
- **The build can't be gated.** `verify_build` finds a dirty tree, no commits or an unpushed branch.
- **The merge fails.** This can be a conflict with base, a gate failure after the sync, or a push or merge error.

## Merge by hand
The human merges on GitHub, then runs `cli merged`. The `pr_merged` signal removes `factory:needs-human`, `finish` removes the worktree and local branch, and the job ends `merged`. The factory doesn't re-run the gate on the human's commits.

## Reject: the rejection flow
`QuickFixWorkflow` passes `reject_to=FlowName.IMPLEMENT` to `build_rounds`, which passes it to `wait_for_human`. On a reject, it runs `reject_to_flow` (`factory/workflows/steps/reject.py`) instead of `reject_job`:
1. **Git cleanup** (`discard`, which runs `discard_build`):
   - closes the PR;
   - deletes the branch on origin and locally, which covers the no-PR case too;
   - removes the worktree.
2. **Clean job folder:**
   - `discard_build` moves `build.md`, `decision.md`, `feedback-*.md` and `round-*/` into `quick-fix-build[-K]/`.
   - `restart_intake` archives `intake.md`.
   - No `rejection.md` is written.
3. **Comment:** "### Factory quick-fix: rejected, moved to `implement`", with the human's reason quoted and a note that implement starts over from base.
4. **Labels**, changed last: `factory:quick-fix`, `factory:needs-human` and `factory:needs-info` are removed, and `factory` is added.
5. The workflow fails with `QuickFixRejected`. The queue drops it and its next poll starts `implement` (`factory-job-<key>`, the same folder and branch name).

`implement`'s intake reads `quick-fix-build/`, the archived intake and the rejection comment as context (`factory/prompts/intake.md`).

`discard` and `move_to_flow` are shared with `hand_off` and `hand_off_build` (`factory/workflows/steps/hand_off.py`). An implement reject still ends the job (`reject_job`).

## Open questions
1. **Merge by hand.** Should the factory run the gate on the human's commits before `cli merged` is accepted, or detect the merge itself ([[Merge by hand]])?
