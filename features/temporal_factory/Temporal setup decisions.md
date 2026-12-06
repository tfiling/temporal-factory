---
type: architecture
status: current
created: 2026-11-24
updated: 2026-12-06
tags:
  - architecture
  - temporal
  - decisions
---

# Temporal setup decisions

The Temporal-specific choices in the factory, with where each lives in the code. Container layout is in [[docker compose setup]]. Stage logic is in [[Pipeline flow]].

## Server (`docker-compose.yml`)

| Decision                                                                                                                   | Where                                                                       | Why                                                                                                                                                                                                      |
| -------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `temporalio/server:1.32.2` with separate one-shot `temporal-schema` and `temporal-namespace` jobs, instead of `auto-setup` | `temporal-schema`, `temporal-namespace` services                            | Per the first run, `auto-setup` was treated as deprecated (not verifiable from the repo). Schema setup and namespace creation are explicit steps that are safe to rerun. Each step is logged by name, and its errors show in `docker compose logs temporal-schema`.                                                                                                          |
| Postgres for persistence **and** visibility, no Elasticsearch                                                              | `DB=postgres12` (env on `temporal`, the SQL plugin name) plus `--plugin postgres12` and the `v12` schema dir in `temporal-schema`; the database is `postgres:19`              | One database is enough for a single-host dev stack. SQL visibility needs Postgres 12 or later; `postgres12` is only the plugin name. We run `postgres:19`.                                                                                                     |
| Health-gated startup chain: postgres → schema → server → (UI) and namespace → worker                                           | `depends_on` conditions                                                     | Observed on the first run (not verifiable from the repo): the worker crashed when it started before Temporal was ready. The namespace job starts once `temporal` has started and loops on `temporal operator cluster health` (up to 5 min) before registering `default`, so the worker waits for a server that answers requests. The server image has no Temporal CLI, so its own healthcheck is `nc -z localhost 7233` (port open only); that gates just the UI, which retries its own connection.                                                                                                                          |
| Single `default` namespace                                                                                                 | `temporal-namespace`; clients connect without a namespace                   | No multi-tenant need yet.                                                                                                                                                                                |
| Dynamic config file `temporal/dynamicconfig/development.yaml`                                                              | mounted at `/etc/temporal/config/dynamicconfig`, `DYNAMIC_CONFIG_FILE_PATH` | Lets server knobs be set without rebuilding.                                                                                                                                                             |
| `system.forceSearchAttributesCacheRefreshOnRead: true`                                                                     | `development.yaml`                                                          | New custom search attributes become visible right away instead of after the cache refreshes (dev-only setting). The code doesn't register or upsert any search attributes yet, so this is precautionary. |
| `BIND_ON_IP=0.0.0.0`, port 7233 published                                                                                  | `temporal` service; clients read `TEMPORAL_ADDRESS` (`worker.py`, `cli.py`; default `localhost:7233`, compose sets `temporal:7233` for worker, UI and namespace job) | Lets the worker container and host tools reach the frontend.                                                                                                                                             |
| Pinned UI `temporalio/ui:2.58.1`                                                                                           | `temporal-ui`                                                               | Per the first run (not verifiable from the repo), version `2.31.2` rendered blank in Chrome because its CSP blocked its own scripts.                                                                                                                       |

## Worker (`factory/worker.py`)

| Decision | Where | Why |
|---|---|---|
| Three task queues: `factory-orchestration`, `factory-agents`, `factory-git` | `factory/core/models.py`, `factory/activities/__init__.py` (`ALL_BY_QUEUE`), `worker.py` | Long Claude agent calls (up to 60 min) don't compete with quick git/GitHub calls, and the queues can be scaled separately later. |
| All three workers in one process; only the orchestration worker registers workflows (`FactoryQueueWorkflow` and every `FLOWS` workflow) | `worker.py` | Simplest deploy. Splitting them is just separate containers on the same queues. |
| Sync activities run on a shared `ThreadPoolExecutor(16)`; agent activities are `async` | `worker.py`, `activities/agents.py` | git/gh calls are blocking subprocesses. The Agent SDK is async and streams. |
| Startup config check: the worker exits if a flow with a `label` isn't issue-driven | `worker.py`, `workflows/registry.py` (`config_errors`) | The queue could never start such a flow; fail at boot, not at runtime. |
| Only `factory.activities.*` and `factory.core.*` imported through `workflow.unsafe.imports_passed_through()` | every module under `factory/workflows/` | Keeps the sandbox from re-importing activity modules (subprocess, SDK), while workflow code is imported normally so the sandbox rejects time, random and IO calls in it. |

## Workflows

| Decision | Where | Why |
|---|---|---|
| One flow run per issue, ID `<flow prefix>-<issue>` (`implement`: `factory-job-<issue>`; `quick-fix`: `factory-quick-fix-<issue>`; `ci-dry-run` has no issue: `factory-ci-dry-run-<UTC timestamp>`) | `workflows/registry.py` (`workflow_id`), `cli.py`, `queue.py` | A deterministic ID addresses the job from the CLI (signals/queries) and prevents **concurrent** duplicate runs for one issue. The CLI sets no ID reuse policy (`cli.py`), so a finished issue can be rerun from the CLI; only the queue guards reruns (`ALLOW_DUPLICATE_FAILED_ONLY`). |
| Workflow code is pure stage logic; all IO in activities | `workflows/` (CLAUDE.md rule) | Keeps workflow code deterministic, as Temporal requires. |
| Expected failures are return values, not exceptions (gate FAIL, merge conflict, BLOCKED build, unverifiable build) | `gate.py`, `merge.py`; BLOCKED comes from `run_builder` status (`workflows/steps/build.py`); `verify_build` returns a problem string | Temporal retries exceptions. A failed gate is a normal outcome that the workflow should route on, not retry. |
| Malformed agent output raises `ApplicationError(non_retryable=True)` | `activities/agents.py` | Rerunning the same prompt rarely fixes a broken contract and it costs money. Fail fast and visibly. |
| Hand-off between flows goes through labels and the queue, never a workflow start | `workflows/steps/hand_off.py` (`move_to_flow`: `restart_intake`, `edit_labels`), `steps/reject.py` (`reject_to_flow`), `quick_fix.py` | Quick-fix escalates to `implement` by swapping the issue's flow label; the queue starts `implement` (its own ID, `factory-job-<issue>`) on its next poll. Workflow code starts no other workflow and the queue stays the only starter. After a build-stage hand-off or rejection, quick-fix ends by raising a non-retryable `ApplicationError` (`QuickFixTooComplex`, `QuickFixRejected`), so the run shows as failed and its ID stays reusable under `ALLOW_DUPLICATE_FAILED_ONLY`; a hand-off at intake returns normally. `HANDED_OFF` is a terminal stage, so the queue frees the slot. |
| Human interaction through signals (`author_replied`, `human_feedback`, `reject`, `pr_merged`) plus `wait_condition` with **no timeout** | `workflows/base.py` (signals), `workflows/steps/human.py`, `steps/intake.py` (`wait_condition`); `cli.py` sends them, and queries `status` first to refuse `feedback` outside `needs-human` and `reject` outside `needs-info`/`needs-human` and likewise `merged` outside `needs-human` and `replied` outside `needs-info`; a missing job exits 3; the queue also sends `author_replied` (see Queue) | A job can wait durably for days without holding a worker. A wait never expires by design; stuck waits are surfaced by [[PRD - Pending human decisions view]]. |
| Operator path: signals go through stage-guarded CLI commands, and the scripts never call `cli run` | `factory/cli.py` (`WAITING_FOR`, `runs`), `scripts/job/` | An early signal stays set and fires at the next wait ([[Signals fire late]]). `cli run` has no parent, so the queue can't see the job, and with the default id-reuse policy it can restart a completed run; the queue starts runs with `ALLOW_DUPLICATE_FAILED_ONLY`. The scripts leave starting to the queue and use `cli runs` to see what is open. |
| Progress exposed through a `status` query, not activity output | `workflows/base.py`, `queue.py` `status` | `factory.cli status` / `queue-status` read live state without touching history. |
| Builder session ID kept in workflow state and passed back on retry rounds | `workflows/steps/build.py` `build_round` | Round N+1 resumes the same Claude conversation (`resume=`). |
| `route_job` is a **local** activity | `workflows/steps/prepare.py`; 10 s start-to-close, no retry policy set (Temporal default: unlimited attempts) | Pure config lookup, so a full task-queue round-trip isn't worth it. |

## Queue (`factory/workflows/queue.py`)

| Decision | Where | Why |
|---|---|---|
| Singleton `FactoryQueueWorkflow` (ID `factory-queue`) polling the issue tracker every 60s | `queue.py`, `QueueInput.poll_seconds` (`core/models.py`) | Per the module docstring, a port of v2's `cmd_queue` (not checked against the example here). A `poke` signal skips the wait; nothing in the repo sends it, so it is sent by hand (UI or `temporal` CLI). |
| A failed poll doesn't fail the queue | `queue.py` (`except ActivityError`) | `list_queue_issues` failing after its retries (e.g. invalid `config.json`) is logged; nothing is dispatched until the next poll. |
| Jobs are child workflows with `ParentClosePolicy.ABANDON` | `queue.py` `start_child_workflow` | Restarting or terminating the queue doesn't kill running jobs. |
| `WorkflowIDReusePolicy.ALLOW_DUPLICATE_FAILED_ONLY` | same | A failed job can be rerun by the queue, including a quick-fix that was rejected or handed off (it fails on purpose). Merged issues and `implement` rejections complete successfully and aren't rerun. |
| Jobs report state back with a `job_state` signal; the queue keeps no child handles | `workflows/base.py` `notify`, `queue.py` `job_state` | The queue's state stays small and serializable, so it survives `continue_as_new`. |
| `continue_as_new` when `is_continue_as_new_suggested()` | `queue.py` | Keeps the endlessly polling queue's history bounded. |
| Flow chosen by label: the first flow in `config.json` `flows` order whose label the issue has (`quick-fix` before `implement`); flows that aren't issue-driven are skipped | `core/config.py` (`flow_for_labels`), `activities/issues.py` (`list_queue_issues`), `queue.py` | One label per flow, and config order breaks ties when an issue has both. |
| Relabel guard: an issue relabelled mid-job keeps its open job's ID | `queue.py` | The first job keeps the issue until it ends, so two flows never run for one issue at once ([[One job per issue guard]]). |
| The queue signals `author_replied` to a `needs-info` job when its author replied | `queue.py` (`get_external_workflow_handle`) | Resuming a job takes a slot, so the queue resumes it only when one is free. |
| Concurrency counts only working jobs; `needs-info` and `needs-human` don't hold a slot | `queue.py` `_working` | Jobs waiting on people don't block new work. |

## Timeouts and retries (`workflows/options.py`)

| Profile | Timeout | Max attempts | Used for |
|---|---|---|---|
| `GIT` | 5 min start-to-close | 5, backoff ×2 | clone, labels, comments, PR, worktree, escalation |
| `GATE` | 30 min (`CHECKS_CAP`) | 2 | `run_gate` (checks command) |
| `MERGE` | 45 min | 2 | `sync_and_merge`. Idempotent: checks whether the PR is already merged first. |
| `agent_opts(n)` | n min (intake 15, spec/review/approve 30, builder 60), **heartbeat 3 min** | 2 | Claude agents. The activity heartbeats on every SDK message, so a hung agent is detected within 3 min. Caveat: heartbeats are sent per SDK message (`agents.py`), so a long silent tool call (e.g. the builder running checks for over 3 min) also trips the timeout. Builder checks runs are the exception: they heartbeat every 30 s up to `CHECKS_CAP` ([[Builder Stop hook]]). |
| `route_job` (local) | 10 s start-to-close | Temporal default: unlimited attempts (no retry policy set) | `route_job` (`workflows/steps/prepare.py`) |
| `list_queue_issues` | 2 min | 5, backoff ×2 | queue polling (`queue.py`) |

Activities that can retry are written to be idempotent: `ensure_pr` returns the existing PR, `create_worktree` skips an existing one, `restart_intake` archives only once, and `sync_and_merge` checks the merge state first.

## Deploys: no replay safety
Code is never changed while the factory runs workflows: before deploying, every workflow is drained or terminated (including the queue and jobs waiting in `needs-info` or `needs-human`). So the code needs no replay safety: no `workflow.patched` gates, no worker versioning, no compat code for old histories or recorded activity results. Change activity order, signals and stages freely.

## Open questions
- No custom search attributes yet (e.g. `Issue`, `Stage`). They would make the UI filterable and would be the reason for the cache-refresh flag.

