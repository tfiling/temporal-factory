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
A `quick-fix` flow, picked by its own label through the `flows` section of `config.json`, that reuses the shared steps in `factory/flows/steps/` with a lighter setup.

## Requirements
- **R1** New flow in `factory/flows/`, registered in `flows/registry.py` and `config.json` with its own label.
- **R2** ~~Per-flow overrides on `Flow` config: `max_rounds` and `roles`.~~ Deferred again (2026-12-01): no per-flow config for now. Quick-fix uses the global `max_rounds`, and its agents get plain entries in the global `roles`.
- **R3** Composes existing steps only. Any new step follows `factory/flows/steps/CLAUDE.md`.
- **R4** Same outcomes as `implement`: a PR on success, a human question or failure otherwise. A gate FAIL is a return value.
- **R5** Diagram note `Flows/Quick-fix.md`, and `Pipeline flow.md` updated where shared parts change.
- **R6** A change with security impact (intake rates `SURFACES: security`) is never a quick fix, however small: it is handed off to `implement`, which runs the security reviewer. The quick-fix intake answers HANDOFF for it, and the flow hands off an ACCEPT with a security surface anyway.
- **R7** Hand-offs go one way only, from `quick-fix` to `implement`. Nothing ever hands an issue from `implement` to `quick-fix` (see [[#Hand-off]]).

## Hand-off
**Direction: `quick-fix` → `implement` only.** `implement` is the full flow: a spec, all reviewers and an intake that can ask the author or reject. Every issue the quick-fix flow can't finish safely ends up there. No path leads back.

**When it happens.** At quick-fix intake, before any worktree, branch or PR exists:
- The intake answers `HANDOFF`: the issue isn't small, needs a design or product decision, touches a sensitive area, needs a review beyond code and UI, or lacks details the builder needs.
- The intake answers `ACCEPT` with `SURFACES: security` (R6).

And mid-build (decided 2026-12-01), when the builder is BLOCKED or the rounds run out. The build is discarded and `implement` starts over. Other trouble (the build can't be gated, approver ESCALATE, merge failure) goes to a human, as in `implement`. The human fixes and merges by hand, or rejects a change that isn't a quick fix, which discards the build and moves the issue to `implement` ([[Quick-fix#Rejection]], [[Quick-fix escalation to implement]]).

**What it does at intake** (`hand_off` in `factory/flows/steps/hand_off.py`):
1. Comments the intake body on the issue, headed "handed to `implement`".
2. Archives `intake.md` as `intake-<k>.md` in the job folder (`restart_intake`).
3. Removes `factory:quick-fix` and adds `factory`.
4. Ends the quick-fix workflow as `handed-off`. The queue drops the job, and its next poll starts `implement` (`factory-job-<key>`), which reuses the same job folder.

**What it does mid-build** (`hand_off_build`): closes the PR, deletes the branch and worktree, moves the build's artifacts into `quick-fix-build/`, comments what happened, then does steps 2 and 3 above. The quick-fix workflow then **fails** (`QuickFixTooComplex`), so it shows as a quick fix that didn't work. See [[Quick-fix#Mid-build hand-off]].

`implement`'s intake reads the archived quick-fix intake. If its `## Why` lists missing details, it asks the author for them (NEEDS-INFO). It can also reject the issue.

**No way back.**
- `implement`'s intake decides only ACCEPT, NEEDS-INFO or REJECT. It has no HANDOFF, and no `implement` step adds `factory:quick-fix`.
- An issue that `implement` finds small still runs the full `implement` flow.
- Relabeling a handed-off issue to `factory:quick-fix` by hand isn't supported. While the `implement` job is open, the one-job-per-issue guard blocks it. After an intake hand-off the queue starts nothing even later: `factory-quick-fix-<key>` completed, and the queue never reuses the id of a completed run. After a mid-build hand-off that run failed, so once `implement` ends, relabeling would start a new quick fix.
- To get the quick-fix path for an issue, label it `factory:quick-fix` before any flow runs it.

## Open questions
- Which steps and roles are dropped (for example intake/planning)? What is the default `max_rounds`?
  - Answer and decisions made:
    - quick fix should have a dedicated intake (prompt .md file and potentially different activity or function implementation). the intake prompt should take into account we will not write spec as part of the workflow and the input issue(Linear issue or Github issue) should include all what the builder needs for the implementation
    - intake will not close the issue in case it rejects it and should trigger the implement flow in case it decides the issue is not a trivial quick fix
    - Dedicated quick fix builder that implements based on the description in the input issue i.e. no preliminary work by spec writer 
    - Subset of reviewers. Only run these agents as reviewers: `factory/prompts/reviewer-code.md` and `factory/prompts/reviewer-ui.md` 
    - The intake agent prompt should be aware which reviewers will be included as it would impact its classification whether it is a quick fix or should be processed by the more robust implementation flow
    - The happy flow of a quick fix should be: <dedicated intake> => <dedicated builder> => <gates and reviewers> => <approver> 
    - 2026-12-01:
      - Labels: `factory:quick-fix` for quick fixes, `factory` for the implement flow. Handoff swaps them.
      - An incomplete issue is handed off to implement, whose intake asks for the missing details.
      - The `ui` reviewer runs only when intake reports a `ui` surface.
      - `max_rounds` is the global value, with no per-flow config.
      - Quick-fix intake only answers ACCEPT or HANDOFF.
      - Security impact (`SURFACES: security`) is never a quick fix (R6).
      - ~~Mid-build trouble goes to a human; no automatic mid-build handoff in v1.~~ Revised the same day: a blocked builder or exhausted rounds discard the build, hand off to `implement` and fail the quick-fix workflow. Approver ESCALATE stays with a human, who fixes and merges by hand or rejects; no hand-off signal. 2026-12-02: a quick-fix reject discards the build and moves the issue to `implement` (`QuickFixRejected`).
      - Hand-offs go one way, `quick-fix` → `implement`; never back (R7).
      - See [[Quick-fix]] for the built flow.
- Should the flow escalate to `implement` when the fix turns out not to be small, or just fail?
    - Answer and decisions made: Yes. See my above answers