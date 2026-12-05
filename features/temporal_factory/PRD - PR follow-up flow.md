---
type: prd
status: draft
created: 2026-12-01
tags: [prd, flows, pr, follow-up]
related: "[[Multi-flow structure]]"
---

# PRD: PR follow-up flow

## Problem
Once the factory opens a PR, the job is finished. Review comments, requested changes or a red CI on that PR need a human to fix them or to start a new job by hand.

## Goal
A `pr-follow-up` flow that picks up an existing factory PR, applies the requested changes on its branch, runs the gate and pushes to the same PR.

## Requirements
- **R1** New flow in `factory/workflows/`, registered in `workflows/registry.py` and `config.json`.
- **R2** Works on the existing PR branch (worktree from `origin/<branch>`), not a new branch from base.
- **R3** Input is the PR's review comments and/or failing checks, read by activities (all IO in activities).
- **R4** Reuses shared steps (build, gate, ship). Pushes to the existing PR and never opens a new one.
- **R5** Diagram note `Workflows/PR follow-up.md`, and `Pipeline flow.md` updated where shared parts change.

## Open questions
- Trigger: a label on the PR, a label on the issue, a review event, or `cli`? The queue is issue-based today.
- Workflow id and how it links to the original job (`JobState.workflow_id`, job dir).
- Which comments count: all unresolved ones, or only those after the last factory push?
