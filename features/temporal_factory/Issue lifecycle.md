---
type: architecture
status: current
created: 2026-12-04
tags: [architecture, diagram, labels, linear]
related: "[[Pipeline flow#Labels]]"
---

# Issue lifecycle

How an issue moves through the factory, seen from the tracker. A state is the tuple **labels · Linear status · PR**. Covers [[Implement]] and [[Quick-fix]]. Label owners: [[Pipeline flow#Labels]].

## Linear tracker

```mermaid
stateDiagram-v2
    direction TB

    idle: <b>no labels<br/>──────────<br/>Todo<br/>──────────<br/>no PR</b>
    impl: <b>🔵 factory<br/>──────────<br/>Todo<br/>──────────<br/>no PR</b>
    implActive: <b>🔵 factory<br/>──────────<br/>In Progress<br/>──────────<br/>no PR</b>
    info: <b>🔵 factory + 🟡 needs-info<br/>──────────<br/>In Progress<br/>──────────<br/>no PR</b>
    implPR: <b>🔵 factory<br/>──────────<br/>In Progress<br/>──────────<br/>draft PR</b>
    implHumanNoPR: <b>🔵 factory + 🔴 needs-human<br/>──────────<br/>In Progress<br/>──────────<br/>no PR</b>
    implHumanPR: <b>🔵 factory + 🔴 needs-human<br/>──────────<br/>In Progress<br/>──────────<br/>ready PR</b>
    qf: <b>🟠 factory:quick-fix<br/>──────────<br/>Todo<br/>──────────<br/>no PR</b>
    qfPR: <b>🟠 factory:quick-fix<br/>──────────<br/>In Progress<br/>──────────<br/>draft PR</b>
    qfHumanNoPR: <b>🟠 factory:quick-fix + 🔴 needs-human<br/>──────────<br/>Todo<br/>──────────<br/>no PR</b>
    qfHumanPR: <b>🟠 factory:quick-fix + 🔴 needs-human<br/>──────────<br/>In Progress<br/>──────────<br/>ready PR</b>
    movedIP: <b>🟠 factory:quick-fix<br/>──────────<br/>In Progress<br/>──────────<br/>closed PR</b>
    rejected: <b>no labels<br/>──────────<br/>Canceled<br/>──────────<br/>none or closed PR</b>
    merged: <b>flow label<br/>──────────<br/>Done<br/>──────────<br/>merged PR</b>

    classDef done fill:#dcfce7,stroke:#15803d,color:#14532d

    class merged done

    [*] --> idle
    idle --> impl: 👨‍💻human adds 🔵 factory
    idle --> qf: 👨‍💻human adds 🟠 factory:quick-fix

    impl --> implActive: queue starts implement (or 👨‍💻human: cli run)<br/>sets In Progress (planned)

    %% implement
    implActive --> info: intake NEEDS-INFO · <b>📥 intake</b>
    info --> implActive: 👨‍💻human replied
    info --> rejected: 👨‍💻human rejects issue
    implActive --> rejected: intake REJECT · <b>📥 intake</b>
    implActive --> implPR: gate passes, new PR · <b>🛠️ builder</b>
    implActive --> implActive: gate FAIL, rounds left · <b>🛠️ builder</b>
    implActive --> implHumanNoPR: BLOCKED / TIMEOUT / verify problem / gate FAIL, no rounds · <b>🛠️ builder</b>
    implHumanNoPR --> implActive: 👨‍💻human feedback
    implHumanNoPR --> rejected: 👨‍💻human rejects issue
    implPR --> implPR: review CHANGES, rounds left · <b>👀 reviewer</b>
    implPR --> implHumanPR: escalation (no rounds, approver not APPROVE, merge failure) · <b>✅ approver</b>
    implPR --> merged: Automatic merge · <b>✅ approver</b>
    implHumanPR --> implPR: 👨‍💻human feedback
    implHumanPR --> merged: 👨‍💻human Approves PR
    implHumanPR --> rejected: 👨‍💻human rejects PR

    %% quick-fix
    qf --> impl: Intake: Not a quick fix · <b>⚡📥 quick-fix-intake</b>
    qf --> qfPR: gate passes, new PR · <b>⚡🛠️ quick-fix-builder</b>
    qf --> qfHumanNoPR: TIMEOUT / verify problem · <b>⚡🛠️ quick-fix-builder</b>
    qf --> impl: BLOCKED / gate FAIL, no rounds<br/>(automatic escalation to implement flow) · <b>⚡🛠️ quick-fix-builder</b>
    qfHumanNoPR --> qf: 👨‍💻human feedback
    qfHumanNoPR --> impl: 👨‍💻human: not a quick fix
    qfPR --> qfHumanPR: approver not APPROVE / merge failure · <b>✅ approver</b>
    qfPR --> qfHumanPR: TIMEOUT · <b>⚡🛠️ quick-fix-builder</b>
    qfPR --> qfPR: review CHANGES, rounds left · <b>👀 reviewer</b>
    qfPR --> movedIP: BLOCKED / no rounds left<br/>(automatic escalation to implement flow) · <b>⚡🛠️ quick-fix-builder</b>
    qfPR --> merged: Automatic PR approve + merge · <b>✅ approver</b>
    qfHumanPR --> qfPR: 👨‍💻human decision
    qfHumanPR --> merged: 👨‍💻human Approves PR
    qfHumanPR --> movedIP: 👨‍💻human rejects the PR<br/>Escalates to implement flow

    %% quick-fix PR closed, labels not swapped yet
    movedIP --> implActive: labels swapped to 🔵 factory (`move_to_flow`),<br/>queue starts implement on its next poll

    merged --> [*]
    rejected --> [*]
```

Each state shows, in bold, its labels (🔵 `factory`, 🟠 `factory:quick-fix`, 🟡 `factory:needs-info`, 🔴 `factory:needs-human`), the Linear status and the PR. `merged` keeps whichever flow label it came with. Green is the happy end.

## Actors

Actors on the edges (every human action, with its footguns: [[Human actions]]):
- Agents: <b>📥 intake</b>, <b>⚡📥 quick-fix-intake</b>, <b>🛠️ builder</b>, <b>⚡🛠️ quick-fix-builder</b>, <b>👀 reviewer</b>, <b>✅ approver</b>. <b>📝 spec-writer</b> runs before the build rounds and moves no state.
- 👨‍💻 human, through the tracker or `cli`:
  - adds a flow label: starts the run.
  - replied: comments on the issue; the queue signals the flow, which clears 🟡 (`restart_intake`) and reruns intake.
  - feedback / human decision: `cli feedback`; clears 🔴 and sends the job back to the builder.
  - rejects (issue, PR, or "not a quick fix"): `cli reject`. In implement it ends the run; in quick-fix it closes the PR and moves the issue to implement.
  - Approves PR: merges it by hand (`cli merged`); clears 🔴.
- Automatic escalation to implement (`move_to_flow`): swaps 🟠 for 🔵 and clears 🟡/🔴; a quick-fix PR is closed first.

## Assumptions

Assumptions (Linear GitHub integration defaults):
- Implement start → **In Progress** (`implActive`): planned, see [[Set In Progress when implement starts]]; today only the draft PR does it.
- Draft PR opened → **In Progress**; PR merged → **Done**; PR closed unmerged → no change, so a discarded quick-fix PR leaves the issue In Progress (`movedIP`).
- Labels are not removed on merge.
- **Canceled** is the target for `rejected`: today the factory sets no Linear status, only removes the labels (and closes the PR), so the issue stays Todo/In Progress unless the human cancels it.
- `rejected` is terminal: the queue never reuses a completed run's id, so re-adding a flow label does not restart it.
