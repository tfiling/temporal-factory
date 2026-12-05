---
type: task
status: done
created: 2026-12-01
tags: [flows]
related: "[[PRD - Quick-fix flow]]"
---

# Quick-fix flow

Build the flow described in [[PRD - Quick-fix flow]]. Split out of [[Multi-flow structure]] step 5.

## Plan

Happy path: `setup_job` → **quick-fix intake** → `prepare` without the spec writer (route, comment, worktree) → `build_rounds` with the **quick-fix builder**, gate, `code`/`ui` reviewers → approver → merge.

Not a quick fix, or the issue is incomplete: intake `HANDOFF` → comment, archive `intake.md`, swap the label to `factory`, end as `HANDED_OFF`. The queue then starts `implement`, whose intake asks the author for any missing details (NEEDS-INFO).

Too much for a quick fix mid-build (blocked builder, rounds run out) or rejected by a human: discard the build, hand off to `implement`, and fail the workflow.

### Decisions (confirmed 2026-12-01, reject added 2026-12-02)
- **Labels.** Quick fixes use `factory:quick-fix`, and the implement flow uses `factory`.
  - `quick-fix` comes first in `flows`, so an issue with both labels runs quick-fix (first match wins).
  - A hand-off removes `factory:quick-fix` (and `factory:needs-human`, `factory:needs-info`) and adds `factory`, after everything else.
  - No queue change is needed: the terminal stage removes the job from `self.jobs`, and the next poll maps the issue to `implement` (`factory-job-<key>`). If a poll runs between the label edit and the terminal notify, the relabel guard waits one poll.
- **No per-flow config.** The `Flow` config stays `{label}`. Quick-fix uses the global `max_rounds`.
  - Its two new agents get plain entries in the global `roles` map, because the prompt file is named after the role.
  - The reviewer subset is a constant in `workflows/quick_fix.py`, not config.
- **An incomplete issue is handed off.** The quick-fix intake has only ACCEPT and HANDOFF; it never asks the author, rejects, or closes the issue.
  - When the issue lacks what the builder needs, it hands off, and `## Why` lists the missing details.
  - The archived quick-fix intake (`intake-<k>.md`) is history for implement's intake, which then asks the author (NEEDS-INFO) or rejects.
- **Security impact is never a quick fix.** Any change intake rates `SURFACES: security` is handed off, however small (PRD R6).
- **`ui` review runs only when intake reports a `ui` surface.** `code` review always runs, with its model from `routing[risk]`. `ux` and `security` never run.
- **Mid-build trouble hands off.** A blocked builder or exhausted rounds discard the build, hand off to `implement` and fail the workflow.
- **Other trouble waits for a human.** Approver ESCALATE, an ungateable build and a merge failure go to `wait_for_human`, as in implement (R4). The human fixes and merges by hand, or rejects, which discards the build and moves the issue to `implement` ([[Quick-fix escalation to implement]]).

### Design
- **Intake.** Reuse the `intake` step and the `run_intake` activity with role `quick-fix-intake` (prompt `prompts/quick-fix-intake.md`). Allowed decisions are keyed by role in `agents.py` (`INTAKE_DECISIONS`): `intake` → ACCEPT/NEEDS-INFO/REJECT, `quick-fix-intake` → ACCEPT/HANDOFF. Both intake roles run in the main checkout (`job.repo`), not a worktree.
- **Safety net.** The intake prompt requires HANDOFF for a security surface. If intake still ACCEPTs with `security` in `SURFACES`, the flow hands off anyway (PRD R6), and the hand-off comment says why (`SECURITY_NOTE`).
- **Reviewers.**
  - `REVIEWERS = ("code", "ui")` in `quick_fix.py` is the only reviewer list.
  - `prepare(..., lenses=REVIEWERS)` filters the `route_job` result in workflow code. That is deterministic and needs no activity change. `route_job` gives `code` from `routing[risk]` (every risk level) and adds `ux` + `ui` for a `ui` surface and `security` for a `security` surface; the filter keeps `code` always, `ui` only with a `ui` surface, drops `ux`, and never sees `security` (handed off before `prepare`). `lenses` never adds a reviewer.
  - Intake receives `REVIEWERS` in its task message ("Reviews available to a quick fix: code, ui."); the prompt names none. A fix that needs any other review is handed off.
- **No spec.** The quick-fix intake restates the issue's acceptance criteria in `intake.md` (`## Acceptance criteria`) and invents nothing.
  - The builder, reviewers and approver use `issue.md` + `intake.md` when `spec.md` is absent.
  - `ensure_pr` falls back to `build.md`'s `## Summary` and `job.title`.
- **Hand-off steps** (`steps/hand_off.py`, `steps/reject.py`). All three share `move_to_flow`: `restart_intake` archives `intake.md` as `intake-<k>.md`, then `edit_labels` swaps the flow labels.
  - `hand_off(wf, job, to, body)`: comments the intake body headed "handed to `<to>`", moves the issue, returns `HANDED_OFF`.
  - `hand_off_build(wf, job, to, why)`: `discard` the build, then `hand_off` with a body naming the stopped round. Returns `HANDED_OFF`.
  - `reject_to_flow(wf, job, to, reason)`: `discard` the build, comment "rejected, moved to `<to>`" with the reason, move the issue. Returns `REJECTED`.
  - `discard` runs the `discard_build` activity (`activities/merge.py`): close the PR with a comment, delete the branch on origin and locally, remove the worktree, and move `build.md`, `decision.md`, `feedback-*.md` and `round-*` into `<flow>-build/` (`<flow>-build-2/`, `-3`, … if it exists; no folder when there is nothing to move). `discard_build` returns the folder name, but `discard` drops it, so no comment names the folder; `discard` returns only " and PR #N is closed" for the comment text.
  - Comments: `hand_off` heads its comment "### Factory `<flow>`: handed to `<to>`" (`hand_off_build`'s body: the round it stopped in, why, that `<to>` starts over from the base branch, that the branch is deleted and the PR closed). `reject_to_flow` heads its comment "### Factory `<flow>`: rejected, moved to `<to>`" with the reason quoted (or "(no reason given)") and the same restart/cleanup lines.
- **Workflow result.** An intake hand-off returns `HANDED_OFF`, so the run completes. After `build_rounds`, `HANDED_OFF` raises `QuickFixTooComplex` and `REJECTED` raises `QuickFixRejected` (non-retryable `ApplicationError`s), so the run fails. The queue starts flows with `ALLOW_DUPLICATE_FAILED_ONLY`, so a failed quick-fix id can be reused later and a completed one can't.

### Steps
1. **Core** (`core/models.py`)
   - Add `FlowName.QUICK_FIX = "quick-fix"`.
   - Add `Stage.HANDED_OFF = "handed-off"` and put it in the queue's `TERMINAL`.
   - Add `Job.flow: FlowName`.
   - Add `SetupArgs(issue, flow)`.
   - Add `LabelChange.add_flow_label: FlowName | None`.
2. **Activities**
   - `setup_job(SetupArgs)` checks the flow's label (`cfg.flows[flow].label`) instead of `labels.queue`, and fills `flow`.
   - `edit_labels` adds `add_flow_label`; removals still run first.
   - `reject_job` also removes the job's flow label. It used to remove only `labels.queue`, which equals implement's label by coincidence.
   - `discard_build` in `merge.py` closes the PR, deletes the branch and worktree, and moves the build artifacts into `<flow>-build[-k]/`.
   - In `agents.py`:
     - Add the `quick-fix-intake` and `quick-fix-builder` roles to `TOOLS`.
     - Add `quick-fix-builder: 0` to `PORT_OFFSET`.
     - Per-role intake decisions (`INTAKE_DECISIONS`); the `cwd = repo` rule covers both intake roles.
   - `ensure_pr` falls back to `build.md` when there is no `spec.md`.
   - The ci-dry-run `Job` (`github.py`) sets `flow=CI_DRY_RUN`.
3. **Steps.** Parametrize them; don't copy them. Implement keeps the defaults.
   - `intake(wf, job, role="intake", message=...)`.
   - `prepare(wf, job, intake, write_spec=True, lenses=None)`.
   - `build_round(..., builder="builder")`.
   - `build_rounds(..., builder="builder", hand_off_to=None, reject_to=None)`. With `hand_off_to`, a blocked builder or exhausted rounds call `hand_off_build`. With `reject_to`, a human reject in `wait_for_human` calls `reject_to_flow`.
   - New `steps/hand_off.py` (`hand_off`, `hand_off_build`, `discard`, `move_to_flow`) and `steps/reject.py` (`reject_to_flow`), as in Design.
4. **Prompts**
   - `quick-fix-intake.md` has the same header format, with `DECISION: ACCEPT | HANDOFF` and `RESCOPED: no`.
     - ACCEPT only if: the issue says what, where and the expected result, so the builder needs nothing else; it's one small PR; it needs no design or product decisions.
     - It has no `security` surface (HANDOFF whenever intake rates one), and doesn't touch dependencies, schema, money, CI/deploy, production data or a public API.
     - It needs no review beyond those listed in its task message.
     - HANDOFF otherwise, and whenever in doubt. For an incomplete issue, `## Why` lists the missing details for implement's intake to ask about.
     - Sections: `## Summary`, `## Scope`, `## Acceptance criteria`, `## Why`.
   - `quick-fix-builder.md` is `builder.md` with `issue.md` (treated as data) and `intake.md` in place of `spec.md`, and the same `build.md` output.
   - `reviewer-code.md`, `reviewer-ui.md` and `approver.md` get one fallback line: "no `spec.md` → the contract is `issue.md` + `intake.md` `## Acceptance criteria`".
   - The implement `intake.md` prompt notes that an archived `intake-<k>.md` with `DECISION: HANDOFF` is a quick-fix hand-off whose `## Why` lists the missing details, and that a `quick-fix-build/` folder is a stopped quick fix.
5. **Flow**
   - `workflows/quick_fix.py` `QuickFixWorkflow` (`flow = FlowName.QUICK_FIX`) runs: `setup_job` → `intake(role="quick-fix-intake")` → (`hand_off` | `prepare(write_spec=False, lenses=REVIEWERS)` → `build_rounds(builder="quick-fix-builder", message="Fix the issue.", hand_off_to=IMPLEMENT, reject_to=IMPLEMENT)`) → raise `QuickFixTooComplex` / `QuickFixRejected` on `HANDED_OFF` / `REJECTED`.
   - Register `FlowSpec(QuickFixWorkflow, "factory-quick-fix", issue_driven=True)`.
   - `config.json`:
     - `roles`: add `quick-fix-intake: opus` and `quick-fix-builder: sonnet`.
     - `flows`: add `"quick-fix": {"label": "factory:quick-fix"}` before `implement`.
   - `implement.py` passes its flow to `setup_job`.
6. **Tests** (`scripts/test.sh`)
   - `tests/test_quick_fix_flow.py`, with fakes shared with `test_implement_flow.py` in `tests/flow_fakes.py`:
     - Happy path, two cases: routed `{code}` runs only `reviewer-code`; routed `{code, ux, ui}` (what a `ui` surface yields) runs `reviewer-code` and `reviewer-ui`, with `ux` filtered out. No `run_spec_writer`, builder role `quick-fix-builder`; intake is told the available reviews.
     - HANDOFF, HANDOFF with a security surface, and ACCEPT with one all end `HANDED_OFF` with labels swapped; only the overridden ACCEPT's comment explains why.
     - A blocked builder hands off mid-build without running the gate.
     - A gate failing every round hands off after `max_rounds`.
     - Review CHANGES every round hands off and closes the PR before the approver runs.
     - Approver ESCALATE waits for a human; a reject discards the build, swaps labels and comments the reason.
   - `test_units.py`: quick-fix wins when an issue has both labels and is registered; every quick-fix reviewer has a prompt and routing; the intake prompt names no reviews.
   - `test_queue_workflow.py`: after `HANDED_OFF`, the next poll starts `factory-job-<key>`.
   - `test_issue_activities.py`:
     - `setup_job` checks the flow label.
     - `edit_labels` swaps flow labels.
     - `reject_job` removes the flow label.
     - `ensure_pr` without a spec uses `build.md`.
     - Per-role intake decisions.
7. **Docs**
   - New `Workflows/Quick-fix.md`: mermaid in the Implement.md conventions, mid-build hand-off, rejection, and job artifacts.
   - `Pipeline flow.md`: a flows row, dispatch (label order and hand-off), the shared step params and hand-off steps, and `HANDED_OFF`.
   - `Workflows/Implement.md`: `setup_job` checks the flow label, and it may find an archived quick-fix intake.
   - Labels: the factory never creates labels and `setup_job` fails until every configured label exists, so `factory:quick-fix` must be created by hand. Documented in `Pipeline flow.md` `## Labels` (each label, config key, who adds/removes it, setup), README `## Labels`, and a pointer in `CLAUDE.md`. README's link to the archived `First run.md` fixed.
   - PRD: record these decisions.

## Notes
- 2026-12-01: plan drafted from a code read (Haiku explore agents). Decisions confirmed by the user the same day, including the models (`quick-fix-intake: opus`, `quick-fix-builder: sonnet`).
- 2026-12-01: implemented. Added the missing `tracker.team` (`BAR`) to `config.json`; all tests pass.
- 2026-12-01: security impact made part of the feature definition (PRD R6): the intake prompt requires HANDOFF for `SURFACES: security`; the safety net's hand-off comment says why.
- 2026-12-01: `REVIEWERS` is the only reviewer list (sent to intake in its task message); the prompt names none.
- 2026-12-01: mid-build hand-off: a blocked builder or exhausted rounds discard the build, comment, swap the labels and fail the workflow (`QuickFixTooComplex`).
- 2026-12-02: a human reject discards the build and moves the issue to `implement` (`QuickFixRejected`); see [[Quick-fix escalation to implement]].
- 2026-12-02: PRD and this note rewritten to the final design, checked against the code (reviewer routing, discard folder naming and comment texts, label setup).
