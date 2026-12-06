---
type: architecture
status: current
created: 2026-12-01
tags: [architecture, pipeline, diagram, flow]
related: "[[Pipeline flow]]"
---

# Quick-fix flow

`QuickFixWorkflow` (`factory/workflows/quick_fix.py`, id `factory-quick-fix-<issue key>`): a small, fully described issue becomes a merged PR without a spec. Issues labeled `factory:quick-fix` run it (config `flows.quick-fix.label`). It composes the shared steps (see [[Pipeline flow#Shared steps]]). Requirements: [[PRD - Quick-fix flow]].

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

    build -->|BLOCKED| midoff
    build -->|TIMEOUT| human
    verify -->|problem| human
    gate -->|FAIL, rounds left| build
    reviews -->|CHANGES, rounds left| build
    gate -->|FAIL, no rounds left| midoff
    reviews -->|CHANGES, no rounds left| midoff
    reviews -->|all PASS| approver[/"Approver agent (Opus)<br/>decision.md"/]
    approver -->|ESCALATE| human
    approver -->|APPROVE| merge[sync_and_merge]
    merge -->|merged| merged([merged])
    merge -->|conflict / gate fail / push or merge error| human

    human{{"needs-human<br/>escalate_job, wait for signal"}}
    human -->|feedback signal<br/>round budget resets| build
    human -->|reject signal| qfreject
    human -->|pr_merged signal| merged

    midoff["hand_off_build<br/>discard_build: close PR, delete branch + worktree,<br/>move build artifacts to quick-fix-build/;<br/>comment, restart_intake, swap label to factory"]
    midoff --> failed([workflow fails: QuickFixTooComplex<br/>queue starts implement])

    qfreject["reject_to_flow<br/>discard_build; comment the human's reason;<br/>restart_intake, labels: only factory"]
    qfreject --> rejfail([workflow fails: QuickFixRejected<br/>queue starts implement])
```

- **Not a quick fix:** any change with security impact (`SURFACES: security`), however small; the prompt makes intake answer HANDOFF for it. If intake still ACCEPTs one, the flow hands off anyway and the comment says why.
- **Intake** only answers ACCEPT or HANDOFF: it never asks the author, rejects or closes the issue. Only the prompt enforces this: see [[Quick-fix intake can ask]]. An incomplete issue is handed off with the missing details under `## Why`, and [[Implement]]'s intake asks for them. Hand-offs go one way only: `implement` never hands an issue back ([[PRD - Quick-fix flow#Hand-off]]).
- **Reviewers:** `REVIEWERS` (`quick_fix.py`) is the only list. It filters the routed set ([[Implement#Reviewer routing]]; models come from `routing` and `surface_reviewers`), and intake receives it in its task message, so its prompt names no reviewers. A unit test checks that each entry has a prompt and is selected by routing.
- **No spec:** builder, reviewers and approver work from `issue.md` and `intake.md` (`## Acceptance criteria`).
- **Rounds** use the global `max_rounds`.
- **Builder checks:** as in [[Implement]] (Stop hook, checks heartbeat). A checks run over 30 min (`TIMEOUT`) escalates to needs-human instead of handing off, since `implement` would run the same slow checks.
- Cleanup, escalation and merge behave as in [[Implement]]. An intake hand-off happens before the worktree exists and runs no cleanup.

## Mid-build hand-off

A fix that turns out not to be quick goes to `implement`: when the builder writes `STATUS: BLOCKED`, or the rounds run out (the gate fails or reviewers ask for changes in round `max_rounds`). This also applies to rounds after a human's feedback. `build_rounds(..., hand_off_to=FlowName.IMPLEMENT)` runs `hand_off_build` instead of escalating:
1. `discard_build`: closes the PR with a comment, deletes the branch on origin and locally, removes the worktree, and moves `build.md`, `decision.md`, `feedback-*.md` and `round-*/` into `quick-fix-build/` in the job folder (`-2`, `-3` if it exists). `implement` then starts from the base branch with a clean folder.
2. Comments on the issue: the round it stopped in, why (the builder's `## Blocked`, or the last gate or review failure), and that the issue moves to `implement` and the branch and PR are gone.
3. `restart_intake` archives the quick-fix `intake.md` as `intake-K.md`.
4. Swaps `factory:quick-fix` for `factory` and removes `factory:needs-human` and `factory:needs-info`, last, so the queue can't start `implement` on a half-cleaned job.
5. The workflow fails (`ApplicationError`, type `QuickFixTooComplex`, non-retryable). The queue drops the failed job and its next poll starts `implement`.

If an activity fails before the label swap, the workflow fails with the issue still labeled `factory:quick-fix`. The queue may restart the quick fix, since it reuses failed workflow ids; `discard_build` and the label edit are idempotent.

Other trouble still waits for a human: the build can't be gated (`verify_build`), the approver escalates, or the merge fails. The human fixes small issues by hand and merges (`cli merged <issue> --flow quick-fix`), sends feedback, or rejects a change that isn't a quick fix ([[#Rejection]]).

## Rejection

Where the issue goes, labels and status included: [[Issue lifecycle]].

A quick-fix reject (`echo "why" | cli reject <issue> --flow quick-fix`) means "not a quick fix", not "don't build this". `build_rounds(..., reject_to=FlowName.IMPLEMENT)` makes `wait_for_human` run `reject_to_flow` (`steps/reject.py`) instead of `reject_job`:
1. `discard`: `discard_build`, as in the mid-build hand-off (PR closed, branch and worktree gone, build artifacts in `quick-fix-build/`).
2. Comments "### Factory quick-fix: rejected, moved to `implement`" with the human's reason quoted.
3. `move_to_flow`: `restart_intake`, then labels: removes `factory:quick-fix`, `factory:needs-human` and `factory:needs-info`, adds `factory`.
4. The workflow fails (`QuickFixRejected`), and the queue starts `implement` on a clean job folder. No `rejection.md` is written.

`discard` and `move_to_flow` (`steps/hand_off.py`) are shared with the hand-off steps. Implement's reject still ends the job (`reject_job`).

## Job folder artifacts

As in [[Implement#Job folder artifacts]], without `spec.md`. `intake.md` is written by the quick-fix intake; after a hand-off it is `intake-K.md`, and implement uses the same job folder. After a mid-build hand-off or a reject, the build's artifacts are in `quick-fix-build/` (`quick-fix-build-2/`, `-3`, … when it already exists; none when there was nothing to move). The issue and PR comments don't name this folder: `discard_build` returns its name, but `discard` drops it.
