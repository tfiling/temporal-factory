---
type: prd
status: implemented
created: 2026-12-01
tags: [prd, flows, quick-fix]
related: "[[Multi-flow structure]]"
---

# PRD: Quick-fix flow

## Problem
Every queued issue runs the full `implement` flow (`ImplementWorkflow`), with all roles and the global `max_rounds`. Small, well-scoped fixes (typos, one-line bugs, config tweaks) pay the full cost in time and tokens.

## Goal
A `quick-fix` flow, picked by its own label through the `flows` section of `config.json`, that reuses the shared steps in `factory/workflows/steps/` with a lighter setup.

Happy path: **quick-fix intake** → **quick-fix builder** → gates and the `code`/`ui` reviewers → approver → merge. No spec is written.

## Requirements
- **R1** New flow in `factory/workflows/`, registered in `workflows/registry.py` and `config.json` with its own label, `factory:quick-fix`. The `implement` flow uses `factory`.
- **R2** No per-flow config. Quick-fix uses the global `max_rounds`, and its two agents (`quick-fix-intake`, `quick-fix-builder`) have plain entries in the global `roles` map. Per-flow `max_rounds`/`roles` overrides are out of scope.
- **R3** Composes existing steps only. Any new step follows `factory/workflows/steps/CLAUDE.md`.
- **R4** Same outcomes as `implement`: a PR on success, a human question or failure otherwise. A gate FAIL is a return value.
- **R5** Diagram note `Workflows/Quick-fix.md`, and `Pipeline flow.md` updated where shared parts change.
- **R6** A change with security impact (intake rates `SURFACES: security`) is never a quick fix, however small: it is handed off to `implement`, which runs the security reviewer. The quick-fix intake answers HANDOFF for it, and the flow hands off an ACCEPT with a security surface anyway.
- **R7** Hand-offs go one way only, from `quick-fix` to `implement`. Nothing ever hands an issue from `implement` to `quick-fix` (see [[#Hand-off]]).

## Agents
- **Intake** (`prompts/quick-fix-intake.md`, role `quick-fix-intake`). Decides only ACCEPT or HANDOFF; it never asks the author, rejects or closes the issue. No spec follows, so the issue (GitHub or Linear) must hold everything the builder needs. Intake restates its acceptance criteria in `intake.md` and invents nothing. The flow tells intake which reviews a quick fix gets (`code`, `ui`), so a fix that needs any other review is handed off.
- **Builder** (`prompts/quick-fix-builder.md`, role `quick-fix-builder`). Implements from `issue.md` + `intake.md`; there is no spec writer.
- **Reviewers.** Only `reviewer-code.md` and `reviewer-ui.md`. `prepare` routes reviewers as in `implement` (`routing[risk]` gives `code` at every risk level; a `ui` surface adds `ux` and `ui`; a `security` surface adds `security`), then keeps only `code` and `ui`. So `code` always runs, `ui` runs only when intake reports a `ui` surface, `ux` is dropped, and `security` never gets that far (R6 hands it off first). With no `spec.md`, reviewers and the approver use `issue.md` + `intake.md` `## Acceptance criteria` as the contract.
- **Approver.** As in `implement`.

## Hand-off
**Direction: `quick-fix` → `implement` only.** `implement` is the full flow: a spec, all reviewers and an intake that can ask the author or reject. Every issue the quick-fix flow decides it shouldn't build (a hand-off at intake or mid-build, or a human reject) ends up there; other trouble waits for a human (see below). No path leads back.

| When | Trigger | Step | Quick-fix workflow ends |
|---|---|---|---|
| Intake | `HANDOFF`: not small, needs a design or product decision, touches a sensitive area, needs a review beyond `code`/`ui`, or lacks details the builder needs | `hand_off` | completes as `handed-off` |
| Intake | `ACCEPT` with `SURFACES: security` (R6) | `hand_off` | completes as `handed-off` |
| Mid-build | Builder `BLOCKED`, or the rounds run out (gate or review failing every round, including after human feedback) | `hand_off_build` | fails, `QuickFixTooComplex` |
| Human reject | A human rejects while the job waits for one: the change isn't a quick fix | `reject_to_flow` | fails, `QuickFixRejected` |

Other trouble (the build can't be gated, approver ESCALATE, merge failure) goes to a human, as in `implement`. The human fixes and merges by hand, or rejects ([[Quick-fix#Rejection]], [[Quick-fix escalation to implement]]).

**Moving the issue** (`move_to_flow`, `factory/workflows/steps/hand_off.py`), shared by all three steps:
1. Archives `intake.md` as `intake-<k>.md` in the job folder (`restart_intake`).
2. Removes `factory:quick-fix`, `factory:needs-human` and `factory:needs-info`, and adds `factory`. Labels change last, so the queue can't start `implement` early.

**At intake** (`hand_off`): comments the intake body on the issue, headed "handed to `implement`", then moves the issue. The queue drops the job, and its next poll starts `implement` (`factory-job-<key>`), which reuses the same job folder.

**Mid-build and on reject**, the build is discarded first (`discard_build`): the PR is closed with a comment, the branch is deleted on origin and locally, the worktree is removed, and `build.md`, `decision.md`, `feedback-*.md` and `round-*/` move into `quick-fix-build/` (`quick-fix-build-2/`, `-3`, … if it already exists). Then:
- `hand_off_build` comments "### Factory quick-fix: handed to `implement`": the round it stopped in, why, that `implement` starts over from the base branch, and that the branch is deleted and the PR closed. See [[Quick-fix#Mid-build hand-off]].
- `reject_to_flow` comments "### Factory quick-fix: rejected, moved to `implement`" with the human's reason quoted, that `implement` starts over from the base branch, and that the branch is deleted and the PR closed. See [[Quick-fix#Rejection]].

No comment names the `quick-fix-build` folder: `discard_build` returns its name, but `discard` doesn't use it.

Both fail the quick-fix workflow, so it shows as a quick fix that didn't work.

`implement`'s intake reads the archived quick-fix intake and any `quick-fix-build/` folder. If the intake's `## Why` lists missing details, it asks the author for them (NEEDS-INFO). It can also reject the issue.

**No way back.**
- `implement`'s intake decides only ACCEPT, NEEDS-INFO or REJECT. It has no HANDOFF, and no `implement` step adds `factory:quick-fix`.
- An issue that `implement` finds small still runs the full `implement` flow.
- Relabeling a handed-off issue to `factory:quick-fix` by hand isn't supported. While the `implement` job is open, the one-job-per-issue guard blocks it. After an intake hand-off the queue starts nothing even later: `factory-quick-fix-<key>` completed, and the queue reuses only the ids of failed runs. After a mid-build hand-off or a reject that run failed, so once `implement` ends, relabeling would start a new quick fix.
- To get the quick-fix path for an issue, label it `factory:quick-fix` before any flow runs it.

## Decisions
- **Labels.** `factory:quick-fix` for quick fixes, `factory` for `implement`. `quick-fix` comes first in `flows`, so an issue with both labels runs quick-fix. A hand-off swaps them. Only a human adds `factory:quick-fix`. The factory never creates labels: `factory:quick-fix` must exist in the tracker, next to `factory`, `factory:needs-info` and `factory:needs-human` ([[Pipeline flow#Labels]]).
- **Intake** is dedicated (own prompt and role) and decides only ACCEPT or HANDOFF. It never closes or rejects an issue. An incomplete issue is handed off, and `## Why` lists the missing details for `implement`'s intake to ask the author.
- **Builder** is dedicated and builds from the issue, with no spec writer.
- **Reviewers** are `code`, plus `ui` when intake reports a `ui` surface. `ux` and `security` never run, so intake must know the subset to classify the issue.
- **Security impact is never a quick fix** (R6).
- **No per-flow config** (R2). `max_rounds` is the global value.
- **Mid-build trouble.** A blocked builder or exhausted rounds discard the build, hand off to `implement` and fail the workflow (`QuickFixTooComplex`).
- **Human escalation.** Approver ESCALATE, an ungateable build and a merge failure wait for a human. The human fixes and merges by hand, or rejects. A quick-fix reject means "not a quick fix", not "don't build this": it discards the build, moves the issue to `implement` and fails the workflow (`QuickFixRejected`).
- **Hand-offs go one way**, `quick-fix` → `implement` (R7).

See [[Quick-fix]] for the built flow.
