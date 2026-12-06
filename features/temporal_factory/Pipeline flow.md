---
type: architecture
status: current
created: 2026-11-23
tags: [architecture, pipeline, diagram]
---

# Pipeline flow

The factory runs several **flows** (Temporal workflows) built from shared **steps**. One note per flow in `Workflows/`; the issue as seen from the tracker (labels · status · PR): [[Issue lifecycle]].

| Flow | Workflow (id) | Started by | Note |
|---|---|---|---|
| `implement` | `ImplementWorkflow` (`factory-job-<issue key>`) | issue label `factory` (GitHub or Linear), or `cli run <issue>` | [[Implement]] |
| `quick-fix` | `QuickFixWorkflow` (`factory-quick-fix-<issue key>`) | issue label `factory:quick-fix`, or `cli run <issue> --flow quick-fix` | [[Quick-fix]] |
| `ci-dry-run` | `CiDryRunWorkflow` (`factory-ci-dry-run-<UTC YYYYMMDD-HHMMSS>`) | `cli dry-run [base]` | [[CI dry run]] |

## Dispatch

`FactoryQueueWorkflow` (`factory/workflows/queue.py`) polls `list_queue_issues`, which lists open issues from the configured tracker carrying any flow's `label` (`config.json` `flows`) and picks each issue's flow: the first entry in `flows` whose label the issue has. The queue starts that flow as a child workflow (`factory/workflows/registry.py`: class and workflow id) while fewer than `concurrency` flows are working; waiting flows (`needs-info`, `needs-human`) don't count. The queue tracks at most one open job per issue across flows: if its labels now resolve to another flow while a tracked job is working or waiting, the queue logs a warning and starts nothing (author replies still go to the open job). Jobs started with `cli run` aren't tracked ([[One job per issue guard]]). To switch flows, let the first job end (merged, rejected, handed off or failed), then relabel. `quick-fix` is listed before `implement`, so an issue with both labels runs `quick-fix`. A hand-off at intake ends the job as `handed-off` after swapping the flow labels, and a quick fix handed off mid-build or rejected by a human fails its workflow after the swap ([[Quick-fix#Mid-build hand-off]], [[Quick-fix#Rejection]]); the queue drops it and the next poll starts the other flow (`factory-job-<issue key>`). A poll that runs between the label edit and that report hits the one-job guard and starts it one poll later. A failed poll (`list_queue_issues` raises after its retries, e.g. on an invalid `config.json`) is logged and nothing is dispatched until the next poll; issues whose flow the queue can't start are skipped with a warning. Flows started by the queue report back with the `job_state` signal (`FactoryWorkflow.notify`) when they start waiting, resume after an author reply or human feedback, or end, keyed by workflow id (when the queue relays an author reply it also marks the job `resuming` itself until the job reports); flows started from the CLI have no parent and don't report. Code never changes while workflows run, so flows carry no replay-safety code ([[Temporal setup decisions#Deploys: no replay safety]]). The issue commands (`run`, `status`, `merged`, `replied`, `feedback`, `reject`) take `--flow <name>` to target an issue-driven flow by hand (default `implement`). `feedback`, `reject`, `merged` and `replied` are refused outside their wait stage; a missing job exits 3. `status` and `queue-status` take `--json`; `cli flow <issue>` prints the flow the issue's labels select and `cli runs <issue>` the run status of each issue-driven flow's workflow id (neither starts anything).

## Issue trackers

`config.json` `tracker` picks where issues come from: `{"kind": "github"}` (default) or `{"kind": "linear", "team": "BAR"}` with `LINEAR_API_KEY`; clone, PRs and merge always use GitHub.

| | GitHub | Linear |
|---|---|---|
| Ref, `<issue>` argument | `#12`; `12` or `#12` | `BAR-12`; `12` or `BAR-12` |
| Issue key (workflow id) | `12` | `BAR-12` |
| Job folder, branch `factory/<id>` | `012-<slug>` | `bar-12-<slug>` |
| PR body first line | `Closes #12` | `Fixes BAR-12` |

- Factory comments: a hidden marker on GitHub; on Linear, the operator's comments starting with `### Factory` ([[Linear factory-comment detection]]).
- A Linear issue leaves the queue when the Linear GitHub integration moves it to Done on merge; the factory never changes Linear states ([[Linear needs the GitHub integration]]).
- Linear labels (`labels` and flow labels) must exist as team or workspace labels outside label groups; `cli tracker-check` checks them, the key and the team ([[Single Linear team]], [[One tracker per deployment]], [[Linear uploads]]).
- Linear's GitHub issue sync mirrors issues, labels and comments both ways; clear open mirrors before switching `tracker` ([[Linear issue sync]]).

## Labels

The factory runs on four tracker labels, named in `config.json` (`labels` and each flow's `label`):

| Label | Config | Means | Added by | Removed by |
|---|---|---|---|---|
| `factory` | `labels.queue`, `flows.implement.label` | run the `implement` flow | a human; a quick-fix hand-off or reject (`move_to_flow`) | implement intake REJECT (`reject_at_intake`), `reject_job` |
| `factory:quick-fix` | `flows.quick-fix.label` | run the `quick-fix` flow (wins over `factory`) | a human only | `move_to_flow` (hand-off, mid-build hand-off, reject) |
| `factory:needs-info` | `labels.needs_info` | waiting for the author | implement intake NEEDS-INFO | `restart_intake`, `move_to_flow`, `reject_job` |
| `factory:needs-human` | `labels.needs_human` | waiting for a human | `escalate_job` | human feedback (`write_feedback`), a merge (`merged` signal), `move_to_flow`, `reject_job` |

How labels, Linear status and the PR change together: [[Issue lifecycle]].

**Setup.** The factory never creates labels; create all four in the tracker before the first run. On GitHub: `gh label create <name> --repo <TARGET_REPO>`. On Linear: team or workspace labels, outside label groups. `cli tracker-check` lists each as `ok` or `MISSING` (either tracker), and `setup_job` fails every job (non-retryable, "labels missing … create them") until all of them exist (`configured_labels`: `labels` plus every flow label).

## Shared steps

`factory/workflows/base.py` `FactoryWorkflow` holds the state every flow shares (stage, round, waits, PR, cost, builder session), the `status` query, the signals (`author_replied`, `human_feedback`, `reject`, `pr_merged`), `notify` (report to the queue), `reporting` (report the terminal stage or FAILED) and `finish` (cleanup_worktree + terminal stage).

| Step | Module | Does |
|---|---|---|
| `intake`, `wait_for_author`, `reject_at_intake` | `steps/intake.py` | intake agent (`role`, `message`); NEEDS-INFO: comment, label, wait for the author (then `restart_intake`) or a reject; REJECT: comment, remove the flow's label |
| `discard`, `move_to_flow`, `hand_off`, `hand_off_build` | `steps/hand_off.py` | `discard`: `discard_build` (close the PR, delete the branch on origin and locally, remove the worktree, move `build.md`, `decision.md`, `feedback-*.md` and `round-*/` into `<flow>-build/`, or `<flow>-build-2/`, `-3`, … if it exists; the name isn't used in any comment). `move_to_flow`: `restart_intake` (archives `intake.md`), then swap the flow labels and remove `needs-human`/`needs-info` (last, so the queue can't start the next flow early). `hand_off`: comment + `move_to_flow`, end as `handed-off`. `hand_off_build`: `discard` + `hand_off` with what stopped the build. In quick-fix, the workflow then fails (`QuickFixTooComplex`), so the queue sees `failed` |
| `reject_to_flow` | `steps/reject.py` | a human rejected the job as this flow: `discard`, comment the reason, `move_to_flow`, return `rejected`; the quick-fix workflow then fails (`QuickFixRejected`), so the queue sees `failed` |
| `prepare` | `steps/prepare.py` | route reviewers (`route_job`: `routing[risk]` plus `surface_reviewers` per intake surface; `lenses` only filters that result, never adds), intake comment, worktree, spec writer (unless `write_spec=False`) |
| `build_round`, `build_rounds` | `steps/build.py` | (`builder` role) build → verify → gate → PR → reviews; rounds until reviewed, then ship; escalates when the builder is blocked, its checks run passed `CHECKS_CAP` (`TIMEOUT`, never handed off), the build can't be gated, rounds run out or the merge fails; with `hand_off_to`, a blocked builder or exhausted rounds run `hand_off_build` instead of escalating; passes `reject_to` to `wait_for_human` |
| `approve_and_merge` | `steps/ship.py` | approver, then `sync_and_merge` |
| `wait_for_human` | `steps/human.py` | escalate, wait for feedback / reject / merged; with `reject_to`, a reject runs `reject_to_flow` instead of `reject_job` |

## Components and task queues


```mermaid
flowchart LR
    cli[factory.cli] -->|start / signal / query| temporal[(Temporal server)]
    ui[Temporal UI :8080] --- temporal
    temporal --- orch

    subgraph worker [worker container]
        orch["orchestration queue<br/>flows (registry), FactoryQueueWorkflow, route_job"]
        agents["agents queue<br/>intake, spec-writer, builder (and quick-fix roles), reviewer, approver"]
        git["git queue<br/>setup_job, comment_issue, edit_labels, list_queue_issues, restart_intake (via tracker),<br/>setup_dry_run, ensure_pr, create_worktree, verify_build, run_gate,<br/>sync_and_merge, cleanup_worktree, discard_build,<br/>escalate_job, write_feedback, reject_job"]
    end

    orch --> agents & git
    agents -->|Agent SDK| claude[(Claude API)]
    git -->|gh CLI| github[(GitHub target repo)]
    git -->|GraphQL| linear[(Linear team)]
    agents & git --> data[("/data volume<br/>repo/, repo/.worktrees/id, jobs/id/")]
```

