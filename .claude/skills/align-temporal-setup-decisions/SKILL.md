---
name: align-temporal-setup-decisions
description: Bring the vault note `features/temporal_factory/Temporal setup decisions.md` in line with the real code (docker-compose, temporal/ config, worker, flows, queue, timeouts/retries). Full mode checks every decision row against the code changed since a given base commit; scoped mode first decides whether recent changes need any update at all.
when_to_use: When the user asks to check, sync, refresh or update "Temporal setup decisions", the Temporal decisions note, or Temporal server/worker/queue/timeout docs ("make sure Temporal setup decisions is up to date"). Also when the Stop hook asks for the scoped check, or after changing code the note covers (compose, worker, flows options/queue/registry, retry or timeout settings).
argument-hint: "<base-commit> | scoped"
arguments: target
effort: high
---

# Align "Temporal setup decisions" with the code

Argument: `$target`

- **Note** = `features/temporal_factory/Temporal setup decisions.md` (*the note*).
- **Helper** = `${CLAUDE_SKILL_DIR}/scripts/note_changes.sh`. Its watched-file list is read from the note's own backticked paths, plus any changed code whose diff mentions Temporal terms, so it follows the note as it changes. Commands: `paths`, `files [base] [--unseen]`, `diff [base]`, `base`, `mark-checked`, `mark-aligned`.
- **Mode**:
  - `scoped` → **Scoped mode** below (used when the Stop hook asks; base = the stored base from the helper).
  - a commit → **Full mode**, with that commit as base.
  - empty or anything else → ask the user for a base commit (show `git log --oneline -n 15`). Don't guess.

Accuracy is the top priority: a wrong row is worse than a missing one, because agents and people act on it. The note has no line numbers in `Where` (they go stale); keep it that way.

Stored base: !`${CLAUDE_SKILL_DIR}/scripts/note_changes.sh base`

## Scoped mode

### S1. Decide whether an update is needed (Opus 5.5 subagent)
Launch **one** `Agent` with `model: "opus"`, `effort: "high"`, `subagent_type: "general-purpose"`. The model is pinned in the call, not in this skill's frontmatter, because frontmatter `model` doesn't apply when Claude invokes a skill. Prompt it with:
- the paths of the note and the helper; tell it to run `<helper> diff` for the filtered changes and read the note;
- if the diff is over ~400 lines, it doesn't read all of it: it answers `significant` with the changed files as the affected area;
- the rule: a change is **significant** only if it can name a specific note row the change makes wrong, or a Temporal decision the note lacks (image tag, service or startup order, namespace, dynamic config, task queue, worker registration or executor, sandbox passthrough, workflow ID or reuse policy, signal/query, timeout, retry or heartbeat value, local activity, continue-as-new), or a CLI or script path that signals, terminates or starts a workflow (stage guard, `cli runs`, id-reuse policy). **Not significant**: refactors, renames inside a function, logging, tests, comments, formatting, moved code. Default is `no update`;
- the answer format: `no update` + one-line reason, or `significant` + for each item the diff hunk and the note row (or "missing") quoted, or `borderline` + the one question to ask the user.

Don't read the diff yourself.

### S2. Act on the decision
- `no update`: tell the user in one line (*"Temporal note: no update needed — <reason>"*) and run `<helper> mark-checked`. Done.
- `borderline`: ask the user the one question; continue per the answer.
- `significant`: go to **Phase 3**, limited to the affected rows plus one coverage item per changed file. No Phase 1/2 stops.

## Full mode

### Phase 1 — Confirm the change scope (stop and wait)
1. Run `<helper> files <base>` and `git log --oneline <base>..HEAD -- $(<helper> files <base>)`.
2. Show a short table: short hash, subject, relevant files touched. Flag commits that only touch them cosmetically.
3. **Stop.** Ask the user to approve or correct the range and file list. End with this line, verbatim: *"Next, in Phase 3: fan out Haiku 5.5 subagents (`model: "haiku"`) by default; Sonnet 5.5 (`model: "sonnet"`) only where 3b/3c's tier rule says so; I do none of the survey or validation myself."*

### Phase 2 — Inventory the note (stop and wait)
Read the note once and build the check list; each item is one unit of work for a subagent:
- **One item per table row**: section, Decision text, `Where`, files to read.
- **One item per prose section** (`Deploys: no replay safety`) and **per open question** ("still open, or did the code settle it?").
- **Coverage items**, one per area, for Temporal decisions in the code the note lacks: compose services/images/env, dynamic config keys, worker setup (queues, executors, registration, interceptors, data converter), workflows registered in `workflows/`, queue behaviour, timeouts and retry policies in `options.py` and at call sites, and human-facing Temporal operations: signals and queries exposed by `factory/cli.py` and `scripts/job/`, their stage guards, and the id-reuse policy used by `cli run` vs the queue.
- Notes it links to or overlaps (`docker compose setup`, `Pipeline flow.md`, `Workflows/`, `Known limitations/`): only check that links resolve and nothing contradicts.

Present the item count per section and the coverage items. **Stop.** Ask the user to approve or adjust. End with the same verbatim line as Phase 1.

## Phase 3 — Survey with efficient fan-out and align

### 3a. Fan out Haiku 5.5 (the bulk of the work)
Launch one `Agent` per item, all in a single message, `model: "haiku"`, `subagent_type: "Explore"`. One narrow question per agent, with the exact file paths to read so it doesn't search. Examples:
- "The note's row says `temporalio/server:1.32.2` with separate `temporal-schema` and `temporal-namespace` jobs. Read `docker-compose.yml`. Is that the image tag, and do both services exist? Quote both."
- "List every timeout and `RetryPolicy` in `factory/workflows/options.py` with values. Compare with the note's `## Timeouts and retries` table (quoted below). Report differences."
- "List every dynamic-config key in `temporal/dynamicconfig/development.yaml`. Which are not in the note?"

Every answer must include **evidence** — file:line and short quotes for both the note and the code — and a verdict: `aligned` / `doc outdated` / `doc missing` / `doc wrong`. For `Why` cells, only check that the stated reason still matches the code (e.g. "up to 60 min" vs the real timeout); don't judge the reasoning. Rows marked "not verifiable from the repo" are checked only for their `Where` part.

### 3b. Sonnet 5.5 for hard questions only
Use `model: "sonnet"` only for items needing reasoning across many files: queue behaviour end to end, which workflows/activities each worker registers, sandbox passthrough across every module in `factory/workflows/`, whether an open question was settled. State in one line why Haiku can't answer it before launching; if you can't, use Haiku.

### 3c. Validate, tiered
Re-check every non-`aligned` finding and a sample (~1 in 5) of the `aligned` ones, in parallel, with a fresh agent given the question, the answer and its evidence; it returns `confirmed` / `rejected` with its own evidence. Drop rejected findings.
- **Haiku 5.5** for quote-level findings and the `aligned` sample.
- **Sonnet 5.5** only for findings resting on cross-file behaviour.

Don't re-check findings yourself: all survey and validation work goes to subagents with an explicit `model`.

### 3d. Report, then edit
1. Show a table of confirmed findings: section/row, what's wrong, what the code says (file:line), proposed fix.
2. After the user agrees (or already said to just fix), edit the note: keep its table format and tone, update `Where` paths (no line numbers), add rows for missing decisions, remove rows for decisions no longer in the code, move settled open questions into the right table. Keep `status: current` and add or bump an `updated:` date in the frontmatter. Record gaps in `Known limitations/` (with its README index line), not in the note.
3. Re-run a small Haiku fan-out over just the changed rows to confirm each now matches the code.
4. Run `<helper> mark-aligned` so the Stop hook doesn't flag the same changes again.
5. Summarise: rows changed/added/removed, findings left open. Don't commit unless asked.
