---
type: task
status: done
created: 2026-12-01
tags: [flows]
related: "[[PRD - Quick-fix flow]]"
---

# Quick-fix flow

Build the flow described in [[PRD - Quick-fix flow]]. Split out of [[Multi-flow structure]] step 5. Answer the PRD's open questions first.

## Plan

Happy path: `setup_job` → **quick-fix intake** → `prepare` without the spec writer (route, comment, worktree) → `build_rounds` with the **quick-fix builder**, gate, `code`/`ui` reviewers → approver → merge.
Not a quick fix, or the issue is incomplete: intake `HANDOFF` → comment, swap the label to `factory`, archive `intake.md`, end as `HANDED_OFF`. The queue then starts `implement`, whose intake asks the author for any missing details (NEEDS-INFO).

### Decisions (confirmed 2026-12-01)
- **Labels.** Quick fixes use `factory:quick-fix`, and the implement flow uses `factory`.
  - `quick-fix` comes first in `flows`, so an issue with both labels runs quick-fix (first match wins).
  - Handoff removes `factory:quick-fix` and adds `factory`.
  - No queue change is needed: the terminal stage removes the job from `self.jobs`, and the next poll maps the issue to `implement` (`factory-job-<key>`). If a poll runs between the label edit and the terminal notify, the relabel guard waits one poll.
- **No per-flow config for now.** The `Flow` config stays `{label}`. Quick-fix uses the global `max_rounds`.
  - Its two new agents get plain entries in the global `roles` map, because the prompt file is named after the role.
  - The reviewer subset is a constant in `flows/quick_fix.py`, not config.
  - The PRD's R2 (`max_rounds`/`roles` overrides) is deferred again.
- **An incomplete issue is handed off.** The quick-fix intake has only ACCEPT and HANDOFF; it never asks the author, rejects, or closes the issue.
  - When the issue lacks what the builder needs, it hands off, and `## Why` lists the missing details.
  - The archived quick-fix intake (`intake-<k>.md`) is history for implement's intake, which then asks the author (NEEDS-INFO) or rejects.
- **Security impact is never a quick fix.** Any change intake rates `SURFACES: security` is handed off, however small (PRD R6).
- **`ui` review runs only when intake reports a `ui` surface.** `code` review always runs, with its model from `routing[risk]`. `ux` and `security` never run.

### Design
- **Intake.** Reuse the `intake` step and the `run_intake` activity with role `quick-fix-intake` (prompt `prompts/quick-fix-intake.md`). Allowed decisions are keyed by role in `agents.py`, the same way as `TOOLS`: `intake` → ACCEPT/NEEDS-INFO/REJECT, `quick-fix-intake` → ACCEPT/HANDOFF.
- **Safety net.** The intake prompt requires HANDOFF for a security surface. If intake still ACCEPTs with `security` in `SURFACES`, the flow hands off anyway (PRD R6), and the hand-off comment says why.
- **Reviewers.**
  - `REVIEWERS = ("code", "ui")` in `quick_fix.py`.
  - `prepare(..., lenses=REVIEWERS)` filters the `route_job` result in workflow code. That is deterministic and needs no activity change.
  - Intake receives `REVIEWERS` in its task message (the prompt names none), so a fix that needs any other review is handed off.
- **No spec.** The quick-fix intake restates the issue's acceptance criteria in `intake.md` (`## Acceptance criteria`) and invents nothing.
  - The builder, reviewers and approver use `issue.md` + `intake.md` when `spec.md` is absent.
  - `ensure_pr` falls back to `build.md`'s `## Summary` and `job.title`.
- **Mid-build trouble.** A blocked builder or exhausted rounds hand off to `implement` (`hand_off_build`: discard the build, comment, swap labels, fail the workflow). Approver ESCALATE, an ungateable build and a merge failure go to `wait_for_human`, as in implement (R4). The human fixes and merges by hand or rejects, which moves the issue to implement ([[Quick-fix escalation to implement]]).

### Steps
1. **Core** (`core/models.py`)
   - Add `FlowName.QUICK_FIX = "quick-fix"`.
   - Add `Stage.HANDED_OFF = "handed-off"` and put it in the queue's `TERMINAL`.
   - Add `Job.flow: FlowName`.
   - Add `SetupArgs(issue, flow)`.
   - Add `LabelChange.add_flow_label: FlowName | None`.
2. **Activities**
   - `setup_job(SetupArgs)` checks the flow's label (`cfg.flows[flow].label`) instead of `labels.queue`, and fills `flow`. `issues.py:36`, `:45`.
   - `edit_labels` adds `add_flow_label`; removals still run first. `issues.py:79-86`.
   - `reject_job` also removes the job's flow label. Today it only removes `labels.queue`, which equals implement's label by coincidence. `human.py:65`.
   - In `agents.py`:
     - Add the `quick-fix-intake` and `quick-fix-builder` roles to `TOOLS`.
     - Add `quick-fix-builder: 0` to `PORT_OFFSET`.
     - The `cwd = repo` rule covers both intake roles.
     - Per-role intake decisions (`:64`).
   - `ensure_pr` falls back to `build.md` when there is no `spec.md`. `github.py:63-66`.
   - The ci-dry-run `Job` (`github.py:50`) sets `flow=CI_DRY_RUN`.
3. **Steps.** Parametrize them; don't copy them. Implement keeps the defaults.
   - `intake(wf, job, role="intake", message=...)`.
   - `prepare(wf, job, intake, write_spec=True, lenses=None)`.
   - `build_round`/`build_rounds(..., builder="builder")`.
   - New `hand_off(wf, job, result, to)` in `steps/intake.py`:
     - Comments the intake body plus "handed to `<to>`".
     - Calls `edit_labels(remove_flow_label=wf.flow, add_flow_label=to)`.
     - Calls `restart_intake(job)`, which archives `intake.md` as `intake-<k>.md`.
     - Returns `HANDED_OFF`.
4. **Prompts**
   - (Reviewer wording superseded: see Design → Reviewers.)
   - `quick-fix-intake.md` has the same header format, with `DECISION: ACCEPT | HANDOFF` and `RESCOPED: no`.
     - ACCEPT only if: the issue says what, where and the expected result, so the builder needs nothing else; it's one small PR; it needs no design or product decisions.
     - It has no `security` surface (HANDOFF whenever intake rates one), and doesn't touch dependencies, schema, money, CI/deploy, production data or a public API.
     - It needs no review beyond those listed in its task message.
     - HANDOFF otherwise. For an incomplete issue, `## Why` lists the missing details for implement's intake to ask about.
     - Sections: `## Summary`, `## Scope`, `## Acceptance criteria`, `## Why`.
   - `quick-fix-builder.md` is `builder.md` with `issue.md` (treated as data) and `intake.md` in place of `spec.md`, and the same `build.md` output.
   - `reviewer-code.md`, `reviewer-ui.md` and `approver.md` get one fallback line: "no `spec.md` → the contract is `issue.md` + `intake.md` `## Acceptance criteria`".
   - The implement `intake.md` prompt notes that an archived `intake-<k>.md` with `DECISION: HANDOFF` is a quick-fix handoff whose `## Why` lists the missing details.
5. **Flow**
   - `flows/quick_fix.py` `QuickFixWorkflow` (`flow = FlowName.QUICK_FIX`) runs: `setup_job` → `intake` → (`hand_off` | `prepare(write_spec=False, lenses=REVIEWERS)` → `build_rounds(builder="quick-fix-builder", message="Fix the issue.")`).
   - Register `FlowSpec(QuickFixWorkflow, "factory-quick-fix", issue_driven=True)`.
   - `config.json`:
     - `roles`: add `quick-fix-intake: opus` and `quick-fix-builder: sonnet`.
     - `flows`: add `"quick-fix": {"label": "factory:quick-fix"}` before `implement`.
   - `implement.py` passes its flow to `setup_job`.
6. **Tests** (`scripts/test.sh`)
   - `tests/test_quick_fix_flow.py`, with fakes shared with `test_implement_flow.py` (move `make_activities` into a helper module):
     - Happy path: no `run_spec_writer`, builder role `quick-fix-builder`, only the `code` reviewer, plus `ui` when the surface is `ui`.
     - HANDOFF: labels swapped, `restart_intake` called, no worktree, `HANDED_OFF`.
     - HANDOFF with a security surface, and ACCEPT with one, both hand off; only the overridden ACCEPT's comment explains why.
     - Gate fails every round and escalates after `max_rounds`.
     - Blocked builder, then reject.
   - `test_units.py`: quick-fix wins when an issue has both labels, and the quick-fix flow is registered.
   - `test_queue_workflow.py`: after `HANDED_OFF`, the next poll starts `factory-job-<key>`.
   - `test_issue_activities.py`:
     - `setup_job` checks the flow label.
     - `add_flow_label`.
     - `reject_job` removes the flow label.
     - Per-role intake decisions.
7. **Docs**
   - New `Flows/Quick-fix.md`: mermaid in the Implement.md conventions, plus job artifacts.
   - `Pipeline flow.md`: a flows row, dispatch (label order and handoff), the shared step params and `hand_off`, and `HANDED_OFF`.
   - `Flows/Implement.md`: `setup_job` checks the flow label, and it may find an archived quick-fix intake.
   - `First run.md`: create the `factory:quick-fix` label.
   - Known limitations:
     - No mid-build handoff.
     - No per-flow config.
   - PRD: record these decisions, and mark R2 deferred.

## Notes
- 2026-12-01: plan drafted from a code read (Haiku explore agents). Decisions confirmed by the user the same day, including the models (`quick-fix-intake: opus`, `quick-fix-builder: sonnet`).
- 2026-12-01: implemented. Added the missing `tracker.team` (`BAR`) to `config.json`; all tests pass.
- 2026-12-01: security impact made part of the feature definition (PRD R6): the intake prompt requires HANDOFF for `SURFACES: security`; the safety net's hand-off comment now says why.
- 2026-12-01: `REVIEWERS` is now the only reviewer list (sent to intake in its task message), replacing the copy in the prompt.
- 2026-12-01: mid-build hand-off: a blocked builder or exhausted rounds close the PR, delete the branch and worktree, move the build into `quick-fix-build/`, comment, swap the labels and fail the workflow. Approver escalation stays with a human; follow-up in [[Quick-fix escalation to implement]]. Removed the known limitation "No mid-build hand-off".
