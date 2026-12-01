---
type: task
status: todo
created: 2026-11-29
tags: [testing, acceptance, linear, github, skill, scripts]
related: "[[Linear issue tracker]]"
---

# Automated acceptance test

Turn the guided manual acceptance test ([[Linear issue tracker]] §5, run by hand on 2026-11-28/29) into one command. Scripts do every action the user did by hand: Linear UI edits, GitHub issues, merges, replies, rejects and cleanup. A project skill drives them and reports. No step waits for a human.

## Decisions (2026-11-29, by the user)
- **Targets:** reuse Linear team **BAR** and **`tfiling/barav-logistics`**. There's no sandbox, so smoke PRs merge into the real `main`, and smoke issues live in BAR (canceled at the end).
- **Fake agents:** a **stub `claude` binary**, not fake activities in the worker.
- **Driver:** `tests/acceptance/`, not collected by `scripts/test.sh`.

## Goals
- `scripts/acceptance.sh` runs M0–M13 end to end and writes a results table with pass, fail, skip or inconclusive and one line of evidence per step. It exits 1 on any fail.
- Safe on the real targets:
  - it starts only when no factory job is open, and puts the queue and tracker config back the way it found them;
  - its issues and changes are easy to find (tagged with the run id) and cleaned up;
  - reruns don't collide.
- **Cheap by default.** The stub agents make the run free and deterministic, and it should take minutes. Real Claude agents are an opt-in tier.
- A Claude skill (`/factory-acceptance`) runs it, diagnoses failures from Temporal history and agent transcripts, and fills in the task note. That diagnosis is what was done by hand in the BAR-5 incident.

## What the user did by hand → what automates it
| Manual action (step) | Automated by | API |
|---|---|---|
| Check the API key and the GitHub integration's PR automations (M0) | `preflight` | Linear `viewer`, `integrations` (service `github`), `team.gitAutomationStates` (`event`: draftOpen/start/review/merge → `state.type`); `gh repo view` |
| Create the factory labels (M0) | `preflight --fix` | `issueLabelCreate` (team, no parent group); `gh label create` |
| Rename a label and rename it back (M2b/M2c) | `linear label-rename` | `issueLabelUpdate(id, {name})`, always restored in a `finally` |
| Create an issue, set it to Canceled, then label it (M4b) | `linear issue-create --state canceled --label factory` | `issueCreate` with a canceled `stateId`, then `issueUpdate addedLabelIds` (in that order) |
| Add `factory` to the happy-path issue (M5) | `linear label-add` | `issueUpdate addedLabelIds` |
| Answer intake's questions (M5b) | `linear comment` (as the operator, whose replies count) | `commentCreate` |
| Decide an escalation: feedback, merge by hand, or reject (M7/M8) | policy in the scenario | `gh pr merge` + `cli merged`, or `cli feedback` / `cli reject` |
| Open the issue to check its status (M6b/M8b) | `linear issue-get` | `issue { state { type } attachments }` |
| Comment as a second user (M11) | `linear comment --as second` | second key `LINEAR_API_KEY_SECOND`; skipped when unset |
| Create a GitHub issue (M12) | `gh issue create --label factory` | — |
| Switch the tracker and rebuild (M1/M12) | runner | restart the worker with `FACTORY_CONFIG` (already read by `load_config`), so `factory/config.json` is never edited |
| Cancel the smoke issues, revert the README line, delete branches, terminate the queue (M13) | `cleanup` | `issueUpdate stateId` (canceled); `gh issue close`; branch delete; queue terminate (see Smoke changes on `main`) |
| Keep the Mac awake | runner wraps the run in `caffeinate -i` | — |

## Design

### Running on the real stack and targets
- The run uses the normal compose stack, `.env` and `/data/repo`. Its `TARGET_REPO` is barav-logistics, and the tracker team is BAR.
- **Guard:** `preflight` refuses to start while any `factory-job-*` is open. It records whether `factory-queue` was running, terminates it for the run, and restarts it at the end only if it was running before.
- **Worker env per phase.** Compose passes `FACTORY_CONFIG` and `FACTORY_CLAUDE_CLI` through to the worker only when they're set, and the runner restarts the worker with them:
  - `FACTORY_CONFIG=/app/tests/acceptance/config.linear.json` (tracker linear, team BAR), then `…/config.github.json`;
  - `FACTORY_CLAUDE_CLI=/app/tests/acceptance/stub_claude.py` in the stub tier.
  - It's a restart, not a rebuild. A `trap` always restarts the worker with the default env at the end, even on failure or Ctrl-C.
- **Smoke changes on `main`:**
  - Stub builders change only `factory-smoke.md` at the repo root (one line per scenario, tagged with the run id). Every merge is a docs-only change, and `pnpm test:all` still gates it.
  - `cleanup --revert` opens a PR that deletes `factory-smoke.md` and merges it. That's the step the user did by hand with a GitHub revert. Without the flag, the file stays.
- **Run id:** every issue the run creates is titled `Smoke[<run id>]: …`, so reruns don't collide and `cleanup` can find leftovers from earlier runs.
- **Issue sync (two-way, see [[Linear issue sync]]):**
  - Linear mirrors smoke issues to GitHub and back, with their labels. Before the GitHub phase, `cleanup` cancels all of this run's Linear issues. It then waits until no open GitHub issue other than the run's own carries `factory`, and fails clearly on a timeout.
  - The GitHub issue from M12 comes back into Linear as a new BAR issue. `cleanup` finds it by title and cancels it if it's still open.

### Stub agents: a fake `claude` binary
- Production change, one line in `_run_agent`: `ClaudeAgentOptions(cli_path=os.environ.get("FACTORY_CLAUDE_CLI") or None, …)`. Unset, it changes nothing.
- `tests/acceptance/stub_claude.py` (executable, Python in the image) speaks the SDK's stream-json protocol over stdin/stdout:
  - answers the `initialize` control request;
  - reads the user prompt;
  - emits one `assistant` text message and a `result` message (`session_id`, `total_cost_usd: 0`, `is_error: false`).
- **Role:** recognized from the system prompt passed in the CLI args (each `factory/prompts/<role>.md` has a distinct first line). The job folder, worktree, branch and round come from the job header in the user prompt (`job_header`).
- **Behavior:** a plain-text line in the issue body, read from `<job folder>/issue.md`. It's plain text because Linear may drop HTML comments.
  - Example: `stub: intake=needs-info>accept; review=changes>pass; approver=escalate`.
  - `>` means the next attempt or round.
  - `stub: reviewer-ux=no-file` reproduces the BAR-5 incident (see [[Missing agent output file fails the job]]).
- **What each stub writes:** the file its real agent must write: `intake.md`, `spec.md`, `build.md`, `round-N/review-*.md` and `decision.md`. The builder stub also appends to `factory-smoke.md` in the worktree and commits.
- **What runs for real:** the gate (`checks.sh`, i.e. `pnpm test:all` on barav-logistics), all tracker and GitHub IO, PRs, merges, the queue and signals. That's everything the Linear tracker change touched.
- **Brittleness guard:** a contract test in the normal suite (`tests/test_stub_claude.py`) runs the real `_run_agent` against the stub for each role, and checks each activity's parser accepts the files. An SDK upgrade that changes the protocol then fails `scripts/test.sh`, not a 20-minute acceptance run. Pin the stub to the SDK's documented message types, and record the SDK version it was written against.
- **`--agents real`** leaves `FACTORY_CLAUDE_CLI` unset. Scenarios then use small, natural issues, and the driver reacts to whatever intake and the approver decide (see Scenario engine). It costs about $1–3 per run.

### Driver: `tests/acceptance/`, run in the worker image
- Run as `docker compose run --rm worker python -m tests.acceptance <cmd>`. Nothing runs on the host but bash, `docker` and `gh`.
- `scripts/test.sh` / pytest skip the folder (`collect_ignore` in `tests/conftest.py`). Unit tests for the driver's helpers live in it, and the runner calls them explicitly.

Modules:
- `linear_admin.py`: test-only write operations (`issueCreate`, `issueUpdate` state and labels, `issueLabelCreate/Update`, `commentCreate` as either key, `team.states`, `gitAutomationStates`, `integrations`).
  - Built on the production `graphql()` helper in `trackers/linear.py`, so errors map the same way.
  - Kept out of the production `Tracker`, which never changes states.
- `github_admin.py`: `gh issue create/close`, `gh pr create/merge/view`, `gh label create`, branch delete.
- `watch.py`: Temporal helpers.
  - `wait_stage(id, stages, timeout)` polls the workflow query (not `queue-status`, which shows `starting` while a job works).
  - Also: `runs(id)`; `history(id)` for scheduled activities, attempts, failure messages and the non-retryable flag; `last_poll()` for the queue's last `list_queue_issues` result.
- `scenarios.py`: one function per step. Each returns `Result(step, outcome, evidence)` and asserts **tracker behavior** (refs, ids, folders, labels, comments, states, attachments, PR body). It doesn't assert agent judgment.
- `report.py`: writes `tests/acceptance/results/<run>.md` and `.json` (gitignored), in the same table format as the task note.
- `config.linear.json` / `config.github.json`: copies of `factory/config.json` with only `tracker` changed. A unit test keeps them in sync with it.

### Scenario engine (works for the stub and real agents)
- Agent-driven steps run as a loop over the job's stage until it ends, with a timeout per stage:
  - `needs-info`: post the scenario's canned answer as the operator;
  - `needs-human`: apply the scenario's policy (`merge-by-hand`, `feedback`, `reject`);
  - stop at a terminal stage.
- With real agents, an unexpected decision isn't a failure: an ACCEPT where M10 expected a REJECT, or no question in M9. It's recorded as **inconclusive**, and the step falls back to the path it can still check. For example, M9 rejects from `needs-human` instead.

### Steps
| # | Automated |
|---|---|
| M0 | preflight: env, `viewer`, team BAR, labels (not in a group), integration + automation states, repo access, GitHub labels, no open `factory-job-*`, queue state recorded, leftovers of earlier runs cancelled |
| M1 | terminate the queue, restart the worker with the Linear config (+ stub); `scripts/test.sh` runs first as a separate gate |
| M2/M2b/M2c | `tracker-check` exit code and lines; rename and restore a label (restored in a `finally`, even on failure) |
| M3 | bad `<issue>` arguments: exit 1, the message, no new workflow |
| M4 | an issue without the label: `cli run` → one non-retryable `setup_job` failure, no comments |
| M4b | canceled + labeled: `cli run` fails "not open"; the next `last_poll()` doesn't list it |
| M5–M8b | happy path, `stub: intake=needs-info>accept; review=changes>pass; approver=approve` (covers M5a/b, two rounds, auto-merge, Done via the integration, no restart after the merge) |
| M7 | escalation, `stub: approver=escalate`, policy `merge-by-hand` (the path the user took on BAR-5), plus a second issue with policy `feedback` |
| M9 | `stub: intake=needs-info`, then `cli reject` |
| M10 | `stub: intake=reject` |
| M11 | second key: a comment during `needs-info` isn't in `issue.md` and doesn't resume the job; skipped without the key |
| M12 | cancel the Linear-phase issues and wait for their mirrors to close, restart with the GitHub config, GitHub issue with `stub: approver=approve`: `factory-job-<n>`, `0<n>-…`, `Closes #<n>`, merged, closed |
| M13 | cleanup: cancel this run's BAR issues (including M12's mirror), close leftover GitHub issues, delete `factory/*` branches, optional `--revert`, terminate the queue, restore the worker env and the queue's previous state |
| extra | `stub: reviewer-ux=no-file`: today expect a non-retryable failure and a queue restart (documents the bug); after [[Missing agent output file fails the job]], expect a nudge and success |

Independent scenarios run in parallel up to `concurrency`. M2b runs alone, because it breaks the label check for every job.

### Host runner: `scripts/acceptance.sh`
- Usage: `scripts/acceptance.sh [--agents stub|real] [--only M4,M9] [--revert] [--keep]`
- Sources `lib.sh`, wraps everything in `caffeinate -i`, and installs the restore `trap`.
- Runs `scripts/up.sh` when the worker is stale, runs the phases, and prints the results path. Exits 1 on any fail.
- `--keep` skips cleanup, for debugging.
- It always asks once before starting (unless `--yes`), because PRs merge into the real `main` and issues are created in BAR.

### Skill: `.claude/skills/factory-acceptance/SKILL.md`
- When to use: "run the acceptance test", after tracker, queue, flow or activity changes, and before marking such a task done.
- Steps:
  1. Run `scripts/test.sh`.
  2. State the tier, and that it merges into barav-logistics `main`.
  3. Run `scripts/acceptance.sh --yes` in the background (the user's request is the confirmation).
  4. On a fail, diagnose with `python -m tests.acceptance diagnose <workflow id>`, which prints the run history, failures and the agent transcript tail for the failing activity (from `~/.claude/projects` in the worker volume).
  5. Fix, then rerun only the failed steps (`--only`).
  6. Paste the results table into the feature's task note.
- Rules:
  - Never paste keys.
  - Never edit `factory/config.json` for a run.
  - Report inconclusive steps separately from fails.

## Implementation order
Run `scripts/test.sh` after each step.
1. `FACTORY_CONFIG` / `FACTORY_CLAUDE_CLI` passthrough in compose, plus the `cli_path` line, plus the runner skeleton (guard, `trap`, `caffeinate`) and `preflight` (M0).
2. `linear_admin.py` / `github_admin.py` / `watch.py`, with unit tests against a fake `graphql` and a fake `gh`. Check every new mutation and query against the live schema first, as the tracker task did.
3. Deterministic steps without agents: M1–M4b, M2b/c, M3.
4. `stub_claude.py` + its contract test (`tests/test_stub_claude.py`), then M5–M10, M12, M13 and the `--revert` cleanup.
5. Scenario engine for `--agents real`, and the inconclusive outcome.
6. Skill + `diagnose`.
7. Docs:
   - one README line (`scripts/acceptance.sh`);
   - an `## Acceptance test` section in `Pipeline flow.md`;
   - a known-limitations note for what the stub doesn't cover (agent quality, prompt regressions).
8. Prove it: run the stub tier twice in a row (the second run must be clean, which tests reruns and cleanup), then one real tier, and compare with the 2026-11-28/29 manual results.
