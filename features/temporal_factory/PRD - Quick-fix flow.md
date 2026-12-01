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
      - Mid-build trouble goes to a human; no automatic mid-build handoff in v1.
      - See [[Quick-fix]] for the built flow.
- Should the flow escalate to `implement` when the fix turns out not to be small, or just fail?
    - Answer and decisions made: Yes. See my above answers