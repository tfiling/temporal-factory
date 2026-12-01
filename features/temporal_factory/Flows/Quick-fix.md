---
type: architecture
status: current
created: 2026-12-01
tags: [architecture, pipeline, diagram, flow]
related: "[[Pipeline flow]]"
---

# Quick-fix flow

`QuickFixWorkflow` (`factory/flows/quick_fix.py`, id `factory-quick-fix-<issue key>`): a small, fully described issue becomes a merged PR without a spec. Issues labeled `factory:quick-fix` run it (config `flows.quick-fix.label`). It composes the shared steps (see [[Pipeline flow#Shared steps]]). Requirements: [[PRD - Quick-fix flow]].

## Stages

```mermaid
flowchart TD
    issue([GitHub or Linear issue labeled factory:quick-fix]) --> trigger{{"cli run &lt;n&gt; --flow quick-fix or FactoryQueueWorkflow"}}
    trigger --> setup[setup_job<br/>issue open + flow label, issue.md]
    setup --> intake[/"Quick-fix intake agent (Opus)<br/>writes intake.md"/]
    intake -->|"HANDOFF (always for a security surface),<br/>or ACCEPT with a security surface"| hand[comment, swap label to factory,<br/>restart_intake archives intake.md]
    hand --> off([handed-off<br/>queue starts implement])
    intake -->|ACCEPT| route[route_job, filtered to REVIEWERS]
    route --> wt[comment_issue + create_worktree]
    wt --> round

    subgraph round [Round: repeats up to max_rounds]
        build[/"Quick-fix builder agent (Sonnet)<br/>commits, pushes, build.md"/] --> verify[verify_build]
        verify --> gate[run_gate]
        gate -->|PASS| pr[ensure_pr<br/>draft PR, once<br/>issue title + build.md Summary]
        pr --> reviews[/"Routed reviewers in REVIEWERS, in parallel"/]
    end

    build -->|BLOCKED| human
    verify -->|problem| human
    gate -->|FAIL, rounds left| build
    reviews -->|CHANGES, rounds left| build
    gate -->|FAIL, no rounds left| human
    reviews -->|CHANGES, no rounds left| human
    reviews -->|all PASS| approver[/"Approver agent (Opus)<br/>decision.md"/]
    approver -->|ESCALATE| human
    approver -->|APPROVE| merge[sync_and_merge]
    merge -->|merged| merged([merged])
    merge -->|conflict / gate fail / push or merge error| human

    human{{"needs-human<br/>escalate_job, wait for signal"}}
    human -->|feedback signal<br/>round budget resets| build
    human -->|reject signal| rejected([rejected])
    human -->|pr_merged signal| merged
```

- **Not a quick fix:** any change with security impact (`SURFACES: security`), however small; the prompt makes intake answer HANDOFF for it. If intake still ACCEPTs one, the flow hands off anyway and the comment says why.
- **Intake** only answers ACCEPT or HANDOFF: it never asks the author, rejects or closes the issue. An incomplete issue is handed off with the missing details under `## Why`, and [[Implement]]'s intake asks for them. Hand-offs go one way only: `implement` never hands an issue back ([[PRD - Quick-fix flow#Hand-off]]).
- **Reviewers:** `REVIEWERS` (`quick_fix.py`) is the only list. It filters the routed set ([[Implement#Reviewer routing]]; models come from `routing` and `surface_reviewers`), and intake receives it in its task message, so its prompt names no reviewers. A unit test checks that each entry has a prompt and is selected by routing.
- **No spec:** builder, reviewers and approver work from `issue.md` and `intake.md` (`## Acceptance criteria`).
- **Rounds** use the global `max_rounds`. Trouble after intake escalates to a human, as in implement ([[No mid-build hand-off]]).
- Cleanup, escalation and merge behave as in [[Implement]]. A hand-off happens before the worktree exists and runs no cleanup.

## Job folder artifacts

As in [[Implement#Job folder artifacts]], without `spec.md`. `intake.md` is written by the quick-fix intake; after a hand-off it is `intake-K.md`, and implement uses the same job folder.
