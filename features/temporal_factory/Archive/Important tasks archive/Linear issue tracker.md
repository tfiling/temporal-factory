---
type: task
status: done
created: 2026-11-27
tags: [feature, tracker, linear, activities, queue]
related: "[[Pipeline flow]]"
---

# Linear issue tracker

Let a deployment take its work items from one [Linear](https://linear.app) team instead of GitHub issues. Code stays on GitHub: clone, branches, PRs, reviews and merge don't change. Only the **issue side** becomes pluggable: reading the issue, listing the queue, comments, labels and trusted authors.

This note is the full spec. Examples use the real team **Barav (`BAR`)** from the manual test (§5).
- Where §1 says "decided", don't reopen it.
- If the Linear schema only names things differently (a field, a filter, a mutation), use the closest equivalent that keeps §1's behavior and record it in Notes.
- If keeping §1's behavior isn't possible, stop and ask the user.

## 1. Behavior (decided)

### Configuration
- `config.json` gets `"tracker": {"kind": "github"}` (default, also used when the key is missing) or `"tracker": {"kind": "linear", "team": "BAR"}`. `team` is the Linear team **key** (the prefix in `BAR-12`). It is required for `linear` and rejected for `github`.
- One tracker per deployment. GitHub and Linear issues are never mixed in one queue.
- `.env`: `LINEAR_API_KEY` (a Linear personal API key with read and write access) is required only when `kind` is `linear`. `GH_TOKEN` and `TARGET_REPO` stay required in both modes, because PRs and the clone always use GitHub.
- Linear prerequisites (the operator's job):
  - The team exists, and labels named exactly like `config.json` `labels` and each flow label (`factory`, `factory:needs-info`, `factory:needs-human`) exist as team or workspace labels, **not inside a label group** (Linear lets an issue carry only one label per group). `tracker-check` checks both.
  - The Linear GitHub integration is connected to `TARGET_REPO`, with PR automations on for the team. `tracker-check` can't check this; it is only documented.

### Identity
| | GitHub | Linear |
|---|---|---|
| Issue ref (in `issue.md`, agent prompts, errors) | `#12` | `BAR-12` |
| Flow input (`run(issue: int)`) | `12` | `12` (the number within the team) |
| Workflow id | `factory-job-12` | `factory-job-BAR-12` |
| Job id / folder `/data/jobs/<id>` | `012-<slug>` | `bar-12-<slug>` |
| Branch | `factory/012-<slug>` | `factory/bar-12-<slug>` (Linear links branches whose name contains the identifier) |
| PR body first line | `Closes #12` | `Fixes BAR-12` |
| CLI `<issue>` argument | `12` or `#12` | `12` or `BAR-12` (any case) |
| Rejected CLI arguments | `BAR-12`, anything else | another team's key, `#12`, anything else |
| Operator | the `GH_TOKEN` user | the `LINEAR_API_KEY` user (`viewer`) |

`<slug>` is today's `_slugify(title)`: lowercase, runs of non-alphanumerics become `-`, at most 40 characters. A rejected CLI argument exits non-zero with an error naming the expected form, and no workflow is started.

### Queue
- Every poll (60 s), `list_queue_issues` makes one Linear query (more only for pagination, 100 per page). It returns the team's issues that carry any flow label and whose state type is not `completed` or `canceled`. Archived issues are excluded.
- The rest of the queue's behavior is unchanged: flow by label, concurrency, waiting jobs, the author-reply nudge, one job per issue.
- A Linear issue is **open** when its state type is `triage`, `backlog`, `unstarted` or `started` and it isn't archived.

### Reading an issue (`setup_job`, `restart_intake`)
- `setup_job` fails non-retryably, before intake and without commenting, when:
  - any configured label is missing in the tracker: ``Linear labels missing in team BAR or the workspace: factory:needs-human; create them``. The check also runs on GitHub (`gh label list`), as ``GitHub labels missing in <repo>: …``.
  - the issue doesn't exist: `Linear issue BAR-12 not found in team BAR`.
  - the issue isn't open or lacks the `labels.queue` label. Same message as today, with the ref: ``issue BAR-12 is not open with the `factory` label``.
- `issue.md` keeps today's layout:
  - `# Issue BAR-12: <title>`
  - `Opened by <creator displayName>. <url>` (GitHub keeps `@<login>`)
  - "quoted data from **Linear**"
  - the description, or `(empty)` when it is null
  - the trusted comments
- Trusted commenters are the issue's creator and the operator. If no user created the issue (an integration did, e.g. Slack or a form), only the operator is trusted and the header reads `Opened via an integration. <url>`.
- Comments are read flat (thread replies included), oldest first, all pages. Comments with no user (bots, integrations) are dropped.

### Factory comments (decided: no hidden marker on Linear)
- On Linear the factory posts its comment bodies as they are, with no `<!-- factory -->` prefix: Linear's Markdown may not keep HTML comments.
- A Linear comment is a **factory comment** when the operator wrote it **and** its first line starts with `### Factory`. Every factory comment already does (`### Factory intake: …`, `### Factory: needs a human`, `### Factory: rejected`). Keep this check in one function in `trackers/linear.py`.
- What follows:
  - The operator's own replies count as replies, as on GitHub.
  - The factory's comments never count as a reply.
  - An operator comment that starts with `### Factory` is treated as the factory's (known limitation).
- GitHub is unchanged: it keeps the `MARKER` prefix.

### Labels
- The factory adds and removes labels at the same points as today, by name.
- Names resolve to Linear label ids among the team's labels and the workspace labels. A team label wins over a workspace label with the same name. Ids are cached for the life of the worker process.
- Adding a label the issue already has, or removing one it doesn't have, is a no-op. Other labels on the issue are never touched.

### PRs and the issue's end state
- On Linear, the PR body starts with `Fixes BAR-12`. With the Linear GitHub integration, Linear:
  - shows the PR on the issue;
  - moves the issue while the PR is open, per the team's automation settings;
  - moves the issue to **Done** when the PR merges, whether the factory merged it or someone merged it by hand.
- That's how a Linear issue leaves the queue, just as `Closes #12` closes a GitHub issue.
- The factory never changes a Linear issue's workflow state itself. Without the integration, a merged issue stays open with its `factory` label and the operator must close it (known limitation).
- Intake REJECT and `reject` behave as today: they comment and remove labels, and the issue stays open.
- Merging is automatic, as today: when the approver approves, the factory merges the PR into the base branch of `TARGET_REPO`.

### Errors and limits
- Non-retryable `ApplicationError` with the Linear message: auth errors (HTTP 401, GraphQL `AUTHENTICATION_ERROR` / `FORBIDDEN`) and "not found".
- Retryable error, so the activity's retry policy applies: rate limiting (HTTP 429 / `RATELIMITED`), 5xx and network errors.
- Request budget: about 60 queue queries an hour plus a few calls per job step. That is well under Linear's per-key limit of about 1500 an hour.
- Linear upload links (`uploads.linear.app`) in descriptions need auth, so agents only see the link text (known limitation).

### New CLI command: `tracker-check`
`python -m factory.cli tracker-check` checks the configured tracker without Temporal and prints one line per check. It exits with 1 if any check fails.

Linear:
```
tracker: linear, team BAR (Barav)
operator: galtfilin
label factory: ok (team)
label factory:needs-info: ok (workspace)
label factory:needs-human: MISSING
```
GitHub:
```
tracker: github, repo owner/repo
operator: <login>
label factory: ok
```
On failure it prints the reason (bad key, unknown team, missing label) instead of a traceback.

### What doesn't change
- flow structure, stages, activity names and order, task queues, signals
- agents, gate, review, merge, CI dry run
- the `status` / `queue-status` output format (its keys are workflow ids, e.g. `factory-job-BAR-12` on Linear)

## 2. Current GitHub coupling

| Where | Issue side (moves behind the tracker) | Stays GitHub |
|---|---|---|
| `factory/activities/github.py` | `setup_job`, `list_queue_issues`, `restart_intake`, `comment_issue`, `edit_labels`, `current_user`, `_replied_since_question`, `_write_issue_md`, `MARKER` | `gh()`, `gh_json()`, `_ensure_repo` (`gh repo clone`), `setup_dry_run`, `ensure_pr` |
| `factory/activities/human.py` | the issue comment (when there's no PR) and the labels in `escalate_job`, `write_feedback`, `reject_job`; `current_user` | PR ready / comment / close, branch delete |
| `factory/activities/agents.py` `job_header` | `Issue: #{j.issue}` | — |
| `ensure_pr` | `Closes #<n>` | the rest |
| `factory/cli.py` | `int(argv[1])`, `workflow_id(flow, issue)` | — |
| `factory/workflows/queue.py` | `workflow_id(issue.flow, issue.number)` | — |
| prompts | `intake.md:2` "every GitHub issue", `spec-writer.md:16` "quoted data from GitHub", the `spec-writer.md` header `> Issue #<n>` | `approver.md` `gh pr merge` |

## 3. Implementation

### Config (`factory/core/config.py`)
```python
class TrackerConfig(BaseModel):
    kind: Literal["github", "linear"] = "github"
    team: str | None = None  # model_validator: required for linear, None for github
```
Add `FactoryConfig.tracker: TrackerConfig = TrackerConfig()`, and `"tracker": {"kind": "github"}` to `factory/config.json`.

### Pure helpers (`factory/core/issues.py`, new, no IO)
- Dataclasses:
  - `IssueComment(author_id, author_name, body, created_at, from_factory: bool)`
  - `TrackerIssue(number, ref, title, body, url, author_id: str | None, author_name: str | None, open: bool, labels: list[str], comments: list[IssueComment])`
- `render_issue_md(issue, trusted_ids, source) -> str`: today's `_write_issue_md` text, generalized as in §1.
- `replied_since_question(issue, trusted_ids) -> bool`: today's logic, using `from_factory`.
- `issue_key(cfg, n) -> int | str`: `n` on GitHub, `f"{team}-{n}"` on Linear.
- `issue_ref(cfg, n) -> str`: `#n` or `BAR-n`.
- `parse_issue_arg(cfg, text) -> int`: raises `ValueError` carrying the message the CLI prints.
- Move `_quote` and `_slugify` here.

### Trackers (`factory/activities/trackers/`, new)
`__init__.py` holds the `Tracker` `Protocol` and `get_tracker(cfg)`.
```python
class Tracker(Protocol):
    source: str                                                  # "GitHub" | "Linear"
    def describe(self) -> str: ...                               # "linear, team BAR (Barav)" (tracker-check)
    def get_issue(self, number: int) -> TrackerIssue: ...
    def list_open(self, labels: list[str]) -> list[TrackerIssue]: ...  # open issues with ANY label, deduped
    def comment(self, number: int, body: str) -> None: ...
    def edit_labels(self, number: int, add: list[str], remove: list[str]) -> None: ...
    def label_status(self, names: list[str]) -> dict[str, str | None]: ...  # name -> "team" / "workspace" / "ok"; None = missing
    def current_user(self) -> tuple[str, str]: ...               # (id, display name)
    def job_id(self, number: int, title: str) -> str: ...
    def pr_link_line(self, number: int) -> str: ...
```

**`github.py`**: today's `gh` calls, moved without changing behavior.
- `comment` adds the `MARKER` prefix, and `from_factory` = the body starts with `MARKER`.
- Author id = login.
- `label_status` uses `gh label list --json name --limit 500`.

**`linear.py`**: a `graphql(query, variables)` helper built on `urllib.request`.
- POST to `https://api.linear.app/graphql` with header `Authorization: <LINEAR_API_KEY>` (personal keys take no `Bearer`). Map errors as in §1.
- Operations:
  - issue: `issue(id: "BAR-12")` → `id identifier number title description url archivedAt state { type } creator { id displayName } labels(first: 100) { nodes { name } } comments(first: 100, after:) { nodes { body createdAt user { id displayName } } pageInfo { hasNextPage endCursor } }`
  - list: `issues(first: 100, after:, filter: { team: { key: { eq: TEAM } }, labels: { some: { name: { in: LABELS } } }, state: { type: { nin: ["completed", "canceled"] } } })`, with the same fields
  - comment: `commentCreate(input: { issueId, body }) { success }`
  - labels: `issueUpdate(id, input: { addedLabelIds, removedLabelIds }) { success }`, resolving names to ids from `team(id).labels` and `issueLabels(filter: { team: { null: true } })`
  - operator: `viewer { id displayName }`
- Before writing tests, check each operation against the live schema (Linear's API explorer, or an introspection query run in the worker container with the user's key). If there is no atomic add/remove in `issueUpdate`, use `issueAddLabel` / `issueRemoveLabel` per label. Record findings in Notes.
- Cache the team id, label ids, viewer and issue UUIDs per process.

### Activities
- Move `setup_job`, `list_queue_issues`, `restart_intake`, `comment_issue` and `edit_labels` to `factory/activities/issues.py`, **keeping their names**. Temporal records activity names, not modules, so open runs still replay.
  - Update the imports in `workflows/implement.py`, `workflows/queue.py`, `workflows/steps/*.py`, `activities/human.py`, `activities/__init__.py` (still `GIT_QUEUE`) and the tests.
- `setup_job`, in this order:
  1. `_ensure_repo()`
  2. the label check (§1)
  3. `get_issue`
  4. the open + label check
  5. `job_id`
  6. write `issue.md`
  7. return `Job(..., issue_ref=issue.ref)`
- `list_queue_issues`: build `QueueIssue(..., key=str(issue_key(cfg, n)))`; `replied` comes from `replied_since_question` with trusted = {author, operator}.
- `human.py`: issue comments and labels go through the tracker, and PR calls stay `gh`. The `From @<login>` / `By @<login>` texts use the tracker's operator name, with `@` only on GitHub.
- `ensure_pr`: body = `f"{tracker.pr_link_line(job.issue)}\n\n{summary}"`.
- `agents.job_header`: `Issue: {j.issue_ref or f'#{j.issue}'}`.

### Models (`factory/core/models.py`): new fields with defaults only
`Job.issue_ref: str = ""`, `QueueIssue.key: str = ""`.

### Queue and CLI
- `queue.py`: `key = workflow_id(issue.flow, issue.key or issue.number)`. This adds no commands, and recorded GitHub snapshots have an empty `key`, so ids are unchanged and no `workflow.patched` gate is needed.
- `cli.py`:
  - `load_config()`, `parse_issue_arg`, `workflow_id(flow, issue_key(cfg, n))`, and start the flow with `n`.
  - Add `tracker-check` (§1).
  - Usage text: `<issue>` = `12`, `#12` (GitHub) or `BAR-12` (Linear).
  - `run` keeps its current id reuse policy (the default, which allows a new run after a completed one). The queue keeps `ALLOW_DUPLICATE_FAILED_ONLY`.

### Prompts
- `intake.md:2`: "the door every GitHub issue comes through" → "the door every issue comes through".
- `spec-writer.md:16`: "quoted data from GitHub" → "quoted data from the issue tracker".
- Spec header `> Issue #<n>: <issue title>` → `> Issue <ref>: <issue title>` (the ref is the `Issue:` value in the prompt).
- No other prompt changes.

### Order
Run `scripts/test.sh` after each step, and don't start the next step while it fails.
1. Config, `core/issues.py` and their unit tests.
2. `trackers/github.py` and `activities/issues.py`: a pure refactor. Existing tests pass, apart from import paths.
3. `Job.issue_ref`, `QueueIssue.key`, queue, CLI (including `tracker-check` for GitHub), agent header, `ensure_pr`, and the label check in `setup_job`.
4. `trackers/linear.py` and its tests (check the schema first).
5. Prompts.
6. Docs (§6), then the manual acceptance test (§5), then the doc validation (§7).

## 4. Automated tests
- **`core/issues.py`:**
  - `parse_issue_arg`: accepts `12`, `#12` (GitHub) and `12`, `BAR-12`, `bar-12` (Linear); rejects `OPS-12` and `#12` on Linear, `BAR-12` on GitHub, and `x` on both.
  - `issue_key` and `issue_ref`.
  - `render_issue_md`: untrusted comments dropped, factory comments shown as `factory`, null description, no creator, source name.
  - `replied_since_question`: the ported cases, plus "an operator comment after the factory's counts" and "a factory comment alone doesn't".
- **Config:** Linear without `team` fails validation; GitHub with `team` fails; a config without `tracker` loads as GitHub.
- **`trackers/linear.py`** with a fake `graphql`:
  - issue mapping: completed, canceled and archived count as closed; bot comments dropped; comment pages joined
  - `list_open` pagination and dedupe
  - factory-comment detection: operator + `### Factory` → yes; operator otherwise → no; another user + `### Factory` → no
  - label resolution: a team label beats a workspace label; a missing label is non-retryable
  - no-op adds and removes send only the needed ids
  - error mapping: auth and not found are non-retryable, 429 and 5xx retryable
  - `pr_link_line` and `job_id`
- **`trackers/github.py`:** the existing `edit_labels` tests in `tests/test_units.py`, pointed at the new module.
- **Activities with a fake tracker:**
  - `setup_job`: ref, Linear job id, missing-label error, not-open error
  - `list_queue_issues`: sets `key`
  - `ensure_pr`: body per tracker
- **Queue:** `key="BAR-5"` starts child `factory-job-BAR-5`; `key=""` starts `factory-job-5`.
- **CLI:** `tracker-check` output and exit code with a fake tracker; a bad `<issue>` exits non-zero without connecting to Temporal.
- **Data converter:** `Job` and `QueueIssue` JSON without the new fields decode.
- **Replay:** replay the recorded `factory-job-3` history against the new code (see the [[Multi-flow structure]] notes).

## 5. Manual acceptance test (guided, with the user)

### How to run it
- **Roles:** the implementer leads; the user acts in Linear and GitHub.
- **One step at a time:**
  1. Tell the user exactly what to do (UI path, exact text to type).
  2. Wait for them to confirm.
  3. Run the checks yourself (`scripts/cli.sh …`, `docker compose exec worker …`, `gh …`) and compare with **Expect**.
  4. Record pass/fail with one line of evidence in a results table under Notes.
- **On a failure:** stop and diagnose. Tell the user before `scripts/up.sh`, because it interrupts running activities. Then fix, run `scripts/test.sh` and `scripts/up.sh`, and redo the step.
- **API key:** never ask the user to paste it into the chat; they write it into `.env` themselves.
- **Linear access:** you can read Linear through the Linear MCP server (`get_issue`, `list_comments`, `list_issue_labels`) to check the **Expect** column. Use it read-only, except to create the labels in M0, and only after the user approves.
- **Host commands:** `TARGET_REPO` is in `.env`, not in the host shell. Read it from `.env` for host `gh` commands.

### Before you start, tell the user
- Steps M5–M10 and M12 run Claude agents and cost money; BAR-5 is the expensive one.
- When the approver approves BAR-5, the factory **merges the PR into the base branch of `TARGET_REPO` automatically**, as it does for GitHub issues. The only way to stop it before then is a `reject` while the job waits for a human. If the user doesn't want BAR-5 merged unattended, agree on that before M5; skip M5–M8b and test the happy path on a small `Smoke:` issue instead.

### Under test
**Real issue: [BAR-5 "Implement initial poc spec"](https://linear.app/barav/issue/BAR-5/implement-initial-poc-spec)** in team **Barav (`BAR`)**.

State on 2026-11-28:
- status Todo (`unstarted`)
- created by the user, who is also the operator (Linear display name `galtfilin`)
- no labels, no comments
- the description points to `prds/1_initial_handoff_from_poc.md`, `adrs/ADR-0001-initial-tech-stack.md` and `adrs/ADR-0002-local-dev-env-and-parallel-testing.md` "in barav_logistics repo"
- the team has only the `Feature`, `Improvement` and `Bug` labels, so the factory labels must be created
- Linear suggests the branch `galtfilin/bar-5-…`; the factory's `factory/bar-5-implement-initial-poc-spec` also contains `bar-5`, so the integration still links it

BAR-5 is a large job (a whole POC). Expect intake to either ACCEPT a rescoped first slice or ask for info, and expect several build rounds or an escalation. BAR-5 runs only once. Small throwaway issues named `Smoke: …` cover the error and reject paths. `<a>` and `<c>` are the numbers Linear assigns to them.

Conditional steps (M5a, M5b, M7) pass when their condition doesn't occur.

### Steps
| # | User does | Implementer does | Expect |
|---|---|---|---|
| M0 | Confirm (or create) in Linear: a personal API key (Settings → Account → Security & access → Personal API keys, read + write), written to `.env` as `LINEAR_API_KEY`; the GitHub integration connected to `TARGET_REPO`, with PR automations on for team BAR (Done on merge). Approve creating the labels. | `gh repo view <TARGET_REPO>`, and `gh api repos/<TARGET_REPO>/contents/<path>` for the PRD and both ADR paths. They must exist, i.e. `TARGET_REPO` must be the barav_logistics repo; if not, stop and ask the user. With approval, create the BAR team labels `factory`, `factory:needs-info` and `factory:needs-human` (not in a group) via the Linear MCP server, or have the user create them. | Repo and docs found; `list_issue_labels` for BAR lists the three labels. |
| M1 | — | `scripts/cli.sh queue-status`: if any job is open, stop and ask. Note whether `factory-queue` was running. Set `factory/config.json` `tracker` to `{"kind": "linear", "team": "BAR"}` (temporary, reverted in M12). `scripts/test.sh`, `scripts/up.sh`. | Tests pass, the worker is up. |
| M2 | — | `scripts/cli.sh tracker-check` | Exit 0; `tracker: linear, team BAR (Barav)`, `operator: galtfilin`, three labels `ok`. |
| M2b | Rename `factory:needs-human` to `factory:needs-humanX`. | `tracker-check` | Exit 1, `label factory:needs-human: MISSING`. |
| M2c | Rename it back. | `tracker-check` | Exit 0. |
| M3 | — | `scripts/cli.sh run OPS-1`, `scripts/cli.sh run '#1'`, `scripts/cli.sh status abc` | Each exits non-zero with a message naming the forms `12` and `BAR-12`; no workflow appears in the Temporal UI. |
| M4 | — | Before BAR-5 has a label: `scripts/cli.sh run BAR-5` | `factory-job-BAR-5` fails in `setup_job` after 1 attempt: ``issue BAR-5 is not open with the `factory` label``. `list_comments BAR-5` is still empty. A failed run leaves the id reusable for M5. |
| M4b | Create "Smoke: canceled", set its status to Canceled, **then** add the label `factory` (in that order, so a running queue can't pick it up while it's open). | `scripts/cli.sh run BAR-<a>`, then `queue-status` after the next poll | `run` fails in `setup_job`: not open. The queue doesn't start it. |
| M5 | Add the label `factory` to BAR-5. | `scripts/cli.sh queue` (if not running), then `queue-status` every ~30 s | Within ~60 s `factory-job-BAR-5` appears in `intake`. `docker compose exec worker cat /data/jobs/bar-5-implement-initial-poc-spec/issue.md` shows `# Issue BAR-5: Implement initial poc spec`, `Opened by galtfilin.` and the URL, "quoted data from Linear", and the description quoted. Once intake finishes, `intake.md` cites the PRD and ADR paths, which shows it read them from the clone. |
| M5a | — | Only if intake asked for info: check BAR-5, then `queue-status` after 2 polls. Show the user intake's questions. | A `### Factory intake: NEEDS-INFO` comment on BAR-5, label `factory:needs-info`, no `<!-- factory -->` text. Still `needs-info` after 2 polls: the factory's own comment, written by the operator's account, isn't counted as a reply. |
| M5b | Only after M5a: answer intake's questions in a BAR-5 comment. | `queue-status`, then `issue.md` | Within ~60 s: `resuming` → `intake`; `factory:needs-info` removed; `intake-1.md` exists; `issue.md` shows the factory comment as `factory` and the reply under `galtfilin`. Repeat M5a/M5b until intake decides. |
| M5c | — | Intake decided | **ACCEPT:** a `### Factory intake: ACCEPT` comment, possibly rescoped to a first slice (scope is intake's call). **REJECT:** a `### Factory intake: REJECT` comment, `factory` removed, workflow `rejected`. Record the reason. It's a tracker bug only if the reason shows the PRD or ADRs weren't readable; otherwise improve the issue text with the user, re-add `factory`, and restart with `scripts/cli.sh run BAR-5` (the queue won't reuse the completed id; `run` can). |
| M6 | — | `gh pr list --head factory/bar-5-implement-initial-poc-spec`, `gh pr view` | Draft PR on branch `factory/bar-5-implement-initial-poc-spec`; body first line `Fixes BAR-5`. |
| M6b | Open BAR-5 in Linear. | `get_issue BAR-5` (attachments, status) | The PR is attached to BAR-5; the status moved per the team's automation (e.g. In Progress or In Review). |
| M7 | Only if the job escalates (`needs-human`): read the factory's comment, then send feedback (`echo "…" \| scripts/cli.sh feedback BAR-5`) or reject (`echo "…" \| scripts/cli.sh reject BAR-5`). | `queue-status`, BAR-5 labels | On escalation: label `factory:needs-human` on BAR-5, and a `### Factory: needs a human` comment on the PR (on BAR-5 if there's no PR yet). After feedback: the label is removed and the next round starts. After reject: a `### Factory: rejected` comment on BAR-5, labels removed, PR closed; record M8/M8b as skipped. Escalation is an expected outcome for a POC-sized job, not a failure. |
| M8 | — | `queue-status` and `scripts/cli.sh status BAR-5` until the job is done | Ends `merged`: PR merged; branch and worktree gone. |
| M8b | Open BAR-5. | After the next poll: `get_issue BAR-5`, `queue-status` | Status Done (type `completed`); the job isn't listed and isn't restarted. |
| M9 | Create "Smoke: reject me" with description "Add the maintainer's contact email to the README." and label `factory`. | Wait for `needs-info`, then `echo "smoke test reject" \| scripts/cli.sh reject BAR-<c>` | A `### Factory: rejected` comment; `factory` and `factory:needs-info` removed; workflow `rejected`; the issue stays open and later polls don't pick it up. If intake doesn't ask for info, rewrite the description with the user until it does: this step tests the reject path, not intake. |
| M10 | Create "Smoke: rewrite the whole project in Rust", label `factory`. | `queue-status`, BAR issue comments | A `### Factory intake: REJECT` comment; `factory` removed; workflow `rejected`; no branch or PR. |
| M11 | Optional; needs a second Linear user in Barav. While a job is in `needs-info` (e.g. during M9), they comment on it. | `issue.md` and `queue-status` after the next poll | The comment isn't in `issue.md`, and the job stays in `needs-info`. Record "skipped" if there's no second user. |
| M12 | Create a GitHub issue in `TARGET_REPO`: "Smoke: GitHub regression", body "Add the line `Factory GitHub smoke test` at the end of README.md. Nothing else.", label `factory`. | Once the queue is idle: set `tracker` back to `{"kind": "github"}`, `scripts/up.sh`, `tracker-check`, wait for the queue to pick up the issue, `gh pr view` | `tracker-check` shows `github` with labels ok; `factory-job-<n>`; folder `0<n>-…` (zero-padded to 3 digits); `issue.md` says "quoted data from GitHub"; PR body starts with `Closes #<n>`; ends `merged`; issue closed. |
| M13 | Cancel the `Smoke:` issues in BAR. Revert the GitHub smoke line in `TARGET_REPO` if wanted. Keep the factory labels in BAR (needed for real use) unless the user says otherwise. | Terminate `factory-queue` in the Temporal UI if it wasn't running before M1. Check that `factory/config.json` has `"tracker": {"kind": "github"}`. Fill in the results table. | Clean state; results table complete. |

Done when every step from M0 to M12 passes. M7 passes when it isn't triggered. M8 and M8b may be recorded as skipped (with the reason) if BAR-5 was rejected or the user chose not to run it unattended; the happy path must then pass on a `Smoke:` issue. M11 may be skipped. Each step needs evidence in Notes.

## 6. Documentation updates (same change)

Keep the existing style: short, one fact per line, no recap. Exact changes:

| File | Change |
|---|---|
| `README.md` | Line 3: "take a GitHub issue labeled `factory`" → "take an issue labeled `factory` (GitHub, or one Linear team)". The `.env` comment in the code block: add `LINEAR_API_KEY (Linear only)`. Commands: add `docker compose run --rm worker python -m factory.cli tracker-check   # tracker config, operator, labels`. "The queue polls GitHub every 60s" → "The queue polls the tracker (`config.json` `tracker`) every 60s". One new bullet: "`<issue>` is `12`/`#12` on GitHub, `12`/`BAR-12` on Linear; Linear needs the factory labels and the Linear GitHub integration ([Pipeline flow](features/temporal_factory/Pipeline%20flow.md#Issue%20trackers))." |
| `.env.example` | After `GH_TOKEN`: the comment `# Linear personal API key, only when config.json tracker.kind is linear` and `LINEAR_API_KEY=`. The `TARGET_REPO` comment → "Repo the factory works on (clone and PRs; also the issues when tracker.kind is github)". |
| `CLAUDE.md` (root) | Add "tracker" to the `config.json` line's list. Nothing else. |
| `factory/activities/CLAUDE.md` | One bullet: "Issue IO (read, list, comment, labels, operator) goes through `trackers/` (`get_tracker(cfg)`, chosen by config `tracker`); repo and PR IO stays in `github.py`. A new tracker implements `Tracker` in `trackers/__init__.py`." |
| `factory/workflows/CLAUDE.md` | Last rule: "`implement` keeps type name `JobWorkflow`, id `factory-job-<issue>`" → "id `factory-job-<issue key>` (`<n>` on GitHub, `<TEAM>-<n>` on Linear, from `QueueIssue.key` / `issue_key`)". |
| `features/temporal_factory/Pipeline flow.md` | Table, implement row: Started by "issue label `factory` (GitHub or Linear), or `cli run <issue>`"; id `factory-job-<issue key>`. Dispatch: "lists open issues" → "lists open issues from the configured tracker". A new `## Issue trackers` section, 4–6 lines: the `tracker` config, a condensed version of the §1 identity table, the factory-comment rule, the Linear end state via the integration, `tracker-check`, links to the new limitation notes. Components diagram: keep `git -->|gh CLI| github[(GitHub target repo)]` and add `git -->|GraphQL| linear[(Linear team)]`; mark the git queue's issue activities "(via tracker)". |
| `features/temporal_factory/Workflows/Implement.md` | Intro: "one GitHub issue becomes a merged PR" → "one issue (GitHub or Linear) becomes a merged PR on GitHub"; id → `factory-job-<issue key>`. Diagram: `issue([GitHub or Linear issue labeled factory])`; setup node `setup_job<br/>clone repo if missing, labels exist, issue open + labeled, issue.md`; PR node adds `body Closes #n / Fixes TEAM-n`. One new bullet: "**Linear:** the issue leaves the queue when the Linear GitHub integration moves it to Done on merge; the factory never changes Linear states." |
| `features/temporal_factory/Temporal setup decisions.md` | Line 52: "polling GitHub every 60s" → "polling the issue tracker every 60s". |
| `features/temporal_factory/Known limitations/` | Five new notes, frontmatter `type: known-limitation`, `status: open`, `created`, `tags`, each 2–5 lines: **Single Linear team** (one team per deployment; numbers are per team; several teams need string flow inputs); **One tracker per deployment** (no mixed queue; switching `tracker` while jobs are open breaks those jobs, so drain the queue first); **Linear factory-comment detection** (the operator + `### Factory` rule and its false positive); **Linear needs the GitHub integration** (without it, merged issues stay open and labeled; close them by hand); **Linear uploads** (agents can't open `uploads.linear.app` links). Add one line for each to the folder's `README.md`, under a new `## Issue trackers` heading. In **Merge by hand**, add one sentence: the queue also doesn't detect a merged PR on Linear. |
| `factory/prompts/` | As in §3. |
| This note | `status: doing` when you start, `done` at the end. Notes: schema findings, any decisions you had to make, the M0–M13 results table. |

Don't touch `First run.md` (historical) or `Workflows/CI dry run.md`, but check them in §7.

## 7. Final documentation validation

Run this after §5 and before marking the task done. Report each check's result to the user.
1. **Stale wording:** `grep -rn "GitHub issue\|gh issue\|Closes #\|polls GitHub\|polling GitHub" README.md CLAUDE.md factory features/temporal_factory --include=*.md`. Every remaining hit must be correct as GitHub-specific (e.g. `First run.md`, the identity tables, this note). Fix the rest.
2. **Names exist:** list every path, function, command, config key and env var named in the files changed in §6 (e.g. `factory/activities/trackers/linear.py`, `get_tracker`, `issue_key`, `QueueIssue.key`, `tracker-check`, `tracker.team`, `LINEAR_API_KEY`) and grep for each in the code. Any miss is a doc bug.
3. **Links resolve:** every `[[...]]` in the changed vault notes names an existing note in `features/temporal_factory/`, and heading links point to an existing heading. README Markdown links, including the `#Issue%20trackers` anchor, point to existing files and headings.
4. **Diagrams render:** extract each changed Mermaid block into the scratchpad and render it with `docker run --rm -v <scratchpad>:/data minlag/mermaid-cli -i /data/<name>.mmd -o /data/<name>.svg`. Zero errors. If the image can't be pulled, ask the user to open the notes in Obsidian and confirm.
5. **Index matches folder:** `Known limitations/README.md` has exactly one line per note file in the folder.
6. **Code matches docs:** `scripts/cli.sh` with no args prints a usage that lists `tracker-check` and the `<issue>` forms as the README states. Every env var the code reads (`grep -rn "environ" factory`) is in `.env.example`, and every one in `.env.example` is read by the code.
7. **Context files stay minimal:** `git diff --stat` shows only a few lines changed in each `CLAUDE.md`, and none of them adds feature details.
8. **Newcomer read:** read README → Pipeline flow → Implement as someone new to the repo, and answer from the docs alone: how to switch to Linear, what Linear needs, what the workflow id and PR body look like, how an issue leaves the queue. Fix any gap.
9. Show the user `git diff --stat` and the doc diffs for review.

## 8. Definition of done
- All of §3 is implemented.
- `scripts/test.sh` is green and the replay check passes.
- §5 passed and is recorded in Notes.
- §6 is applied and §7 is clean.
- `factory/config.json` has `"tracker": {"kind": "github"}`.
- This note has `status: done`.

## 9. Out of scope (follow-ups)
- Linear webhooks.
- The factory changing Linear states.
- Several teams, or mixed trackers. This needs string flow inputs behind `workflow.patched`, or a new workflow type.
- A Linear OAuth app actor, so comments show as "Factory" instead of the operator.

## Notes

### Progress (2026-11-28)
- §3 steps 1–5 and the §6 docs are written; `scripts/test.sh`: 108 passed.
- 2026-11-29: §5 passed (M0–M13, results below; M11 skipped), §7 clean (below), `tracker` back to `github`, `scripts/test.sh` 108 passed. Replay not rerun: no workflow code changed after the replay check. Follow-ups: [[Missing agent output file fails the job]], [[Automated acceptance test]].
- GitHub `tracker-check` against `tfiling/barav_poc`: exit 0, operator `tfiling`, three labels `ok`.
- Replay: the dev server no longer holds `factory-job-3` (no workflows listed). Instead, histories were recorded from the old code with mocked activities (implement: happy, needs-info, feedback, intake reject; queue and one child) and all replay against the new code.

### Schema findings
Checked against the published schema (`linear/linear`, `packages/sdk/src/schema.graphql`); not yet run with a real key.
- All §3 operation, field and filter names exist. `issueUpdate` has atomic `addedLabelIds` / `removedLabelIds`.
- Errors carry `extensions.code`; a bad key is HTTP 401 `AUTHENTICATION_ERROR`.

### Decisions
- Linear caps a query at 10,000 complexity points, so the queue query takes 100 issues with 20 labels and 25 comments each, and fetches the rest per issue.
- The queue also drops non-open state types the filter lets through (e.g. `duplicate`).
- A lookup that returns another identifier (issue moved to another team) counts as not found.
- Labels are removed by the id the issue carries under that name.
- `tracker.team` is upper-cased on load.
- GitHub label check ignores case, as GitHub does.

### Acceptance results
A first pass (M0–M4, 2026-11-28) was interrupted by test-gate setup problems and discarded; `tracker` was reset to `github` and the labels, BAR-5 and the failed `factory-job-BAR-5` run were left in place. Record the full M0–M13 run here.

Second, full pass (2026-11-28):

| # | Result | Evidence |
|---|---|---|
| M0 | pass | `tfiling/barav-logistics` main `82a8938`; PRD and ADR-0001/0002/0003 found; `list_issue_labels BAR` lists the 3 labels (team, no group); BAR-5 Todo, no labels or comments; PR automations: draft/open → In Progress, review → In Review, merge → Done |
| M1 | pass | no open jobs, `factory-queue` not running before M1 (`queue-status`: workflow not found, raw traceback); tracker → linear BAR; 108 passed; worker rebuilt |
| M2 | pass | exit 0; `tracker: linear, team BAR (Barav)`, `operator: galtfilin`, 3 labels `ok (team)` |
| M2b | pass | after renaming to `factory:needs-humanX`: exit 1, `label factory:needs-human: MISSING` |
| M2c | pass | renamed back: exit 0, 3 labels `ok (team)` |
| M3 | pass | `run OPS-1`, `run '#1'`, `status abc`: exit 1, `invalid issue '…': expected 12 or BAR-12`; no new workflow |
| M4 | pass | run `01a2215b…` FAILED: one `setup_job` failure, non-retryable, ``issue BAR-5 is not open with the `factory` label``; `list_comments BAR-5` empty |
| M4b | pass | BAR-6 Canceled + `factory`: `run BAR-6` FAILED, non-retryable ``issue BAR-6 is not open with the `factory` label``; queue started, 2 polls returned `issues: []`, `queue-status` `{'jobs': {}}` |
| M5 | pass | `factory` added 08:57; queue started `factory-job-BAR-5` within one poll (`setup_job` 08:57:50, `run_intake` 08:57:51). `issue.md`: `# Issue BAR-5: Implement initial poc spec`, `Opened by galtfilin. <url>`, "quoted data from Linear", body quoted. `intake.md` cites `src/db/schema.ts`, ADR-0001/0002/0003 and the PRD's problems, so it read the clone. (`queue-status` shows `starting` while a job works, because flows report only waits and the end; `status BAR-5` showed `spec`. This was already the behavior before the change.) |
| M5a | pass (not triggered) | intake didn't ask for info |
| M5b | pass (not triggered) | — |
| M5c | pass | `### Factory intake: ACCEPT` comment by the operator, `RESCOPED: yes`: first slice = archetypes + received items (Postgres, create/list/detail pages); QR, scan, usages left for follow-ups. No `<!-- factory -->` text |
| (incident) | — | Run `01a22160` FAILED at 09:32:10 UTC. Round 2's UX reviewer replied `VERDICT: PASS` without writing `review-ux.md`, and `run_reviewer` treats that as non-retryable. Not a tracker bug; follow-up: [[Missing agent output file fails the job]]. A Mac sleep earlier cost one `run_builder` heartbeat timeout, retried fine. The queue restarted the issue as run `01a22180` at 09:32:49 (id reusable after a failure, issue still labeled), which posted a second intake ACCEPT comment |
| M6 | pass | PR #2 on `factory/bar-5-implement-initial-poc-spec`; body first line `Fixes BAR-5` |
| M6b | pass | `get_issue BAR-5`: PR #2 attached; status In Progress (`started`), per the draft-PR automation |
| M7 | triggered | run `01a22180` ESCALATED after round 2 (all gates and reviews PASS) to get a human's OK on the first DB migration. BAR-5 has `factory` + `factory:needs-human`; `<!-- factory -->` comment on PR #2; stage `needs-human`. Resolved by the user merging PR #2 by hand and running `cli merged BAR-5` |
| M8 | pass | PR #2 MERGED 10:15:10 UTC (`491e162`). `merged` signal → `edit_labels`, `cleanup_worktree` → run COMPLETED, stage `merged`. Worktree and local branch gone. The remote branch `factory/bar-5-…` remains: the `merged` path doesn't delete it (only the factory's own merge and `reject` do). This was already the behavior before the change, the same on GitHub |
| M8b | pass | `get_issue BAR-5`: Done (`completed`) at 10:15:12, 2 s after the merge. Poll at 10:16:59 returned `issues: []`; no new run |
| M9 | pass | BAR-7: intake NEEDS-INFO (asks for the email), then `cli reject BAR-7` → `### Factory: rejected` comment, labels now empty, stage `rejected`, status still Todo (`unstarted`); poll at 10:26:01 `issues: []`. Side finding: Linear's GitHub **issue sync** is on, so it mirrors BAR issues to barav-logistics GitHub issues (#1 "Smoke: canceled", closed, with a `factory` label that Linear created in the repo; #3 "Smoke: reject me") and adds a "synced" comment by the `GitHub` user, which the factory correctly ignores as untrusted |
| M10 | pass | BAR-8: `### Factory intake: REJECT` (a platform rewrite, no body), labels empty, stage `rejected`, no branch or PR |
| M11 | skipped | no second Linear user in Barav |
| M12 | pass | The `factory` and `factory:needs-info` GitHub labels had already been created by Linear's issue sync; created `factory:needs-human` with the user's approval. Tracker → github, worker rebuilt; `tracker-check` exit 0 (`github, repo tfiling/barav-logistics`, operator `tfiling`, 3 labels ok). Issue #5 → `factory-job-5`, folder `005-smoke-github-regression`, `issue.md` "quoted data from GitHub"; PR #6 body `Closes #5`, MERGED, branch deleted; issue #5 CLOSED; stage `merged`, $0.51 |
| M13 | pass | User canceled BAR-6/7/8, merged a README revert (PR #6's revert), deleted the BAR-5 branch; BAR factory labels kept. `factory-queue` TERMINATED (it wasn't running before M1). `config.json` `"tracker": {"kind": "github"}`. Issue sync is **two-way**: GitHub #5 was mirrored into Linear as BAR-9 (with `factory`, now Done), and its factory comments arrived without `<!-- factory -->`, authored by the operator. See [[Linear issue sync]] |

### Target repo test gate
- barav-logistics' `pnpm test:all` runs without Docker when `TEST_DATABASE_URL` is set (its ADR-0003). The worker image now has Node 24, pnpm 12.23.0 and Playwright Chromium; compose adds `test-postgres`.
- Two concurrent nested worktrees in the worker image: both exit 0 in 24s; 0 leftover `barav_test_*` databases.
- `/data/repo` was still a clone of the previous `TARGET_REPO` (`tfiling/barav_poc`), so the first dry run failed with `ERR_PNPM_NO_LOCKFILE`. The old clone was moved aside, then deleted (with its job folder `003-…`). `ensure_repo` now fails non-retryably when the clone's origin isn't `TARGET_REPO`.
- `scripts/dry-run.sh` against barav-logistics main: `GATE: PASS` in 15s (unit, integration, E2E 1/1 each).

### Documentation validation (§7, 2026-11-29)
| # | Result | Evidence |
|---|---|---|
| 1 | pass | remaining hits are GitHub-specific: the identity table (`Pipeline flow.md`), historical `First run.md`, [[Linear issue sync]], and the PR node's `Closes #n / Fixes TEAM-n` |
| 2 | pass | every documented name (functions, `QueueIssue.key`, `tracker-check`, `tracker.team`, env vars, compose services, files) found in the code |
| 3 | pass | all `[[...]]` links and heading links resolve; README links incl. `Pipeline%20flow.md#Issue%20trackers` resolve |
| 4 | pass | `minlag/mermaid-cli`: Pipeline flow (1) and Implement (2) render with no errors, after the edits below too |
| 5 | pass | `Known limitations/README.md`: exactly one line per note (added [[Linear issue sync]]) |
| 6 | pass | usage lists `tracker-check` and the `<issue>` forms as README states. Code reads `FACTORY_CHECKS_CMD` (in `.env.example`), `LINEAR_API_KEY`, `TARGET_REPO`; `TEMPORAL_ADDRESS` comes from compose; `FACTORY_CONFIG`/`FACTORY_DATA` are pre-existing test-only overrides |
| 7 | pass | CLAUDE.md files: 5 lines added, 2 removed, no feature details |
| 8 | pass after fixes | gaps fixed: `Pipeline flow.md` now links [[Linear issue sync]]; the `ensure_repo` origin check is now in the Implement `setup_job` node and failure list, plus one README clause (move `/data/repo` aside after changing `TARGET_REPO`). Worker image and `checks.sh` docs match (Node 24, pnpm 12.23.0, Playwright 1.65.1 = repo) |
| 9 | done | `git diff --stat` and doc diffs shown to the user |
