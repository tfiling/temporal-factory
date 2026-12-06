---
name: align-docs-after-feature
description: Align all docs and context files (Obsidian vault notes under features/temporal_factory/, nested CLAUDE.md files, nested README.md files, and the operator scripts in scripts/job/, which are documentation of how a human operates the factory) with the real code after a big feature landed in the last N commits. Use whenever the user says they finished/completed/delivered a feature, refactor or big change over the last N commits and wants docs, context, PRDs, tasks, flow notes or CLAUDE.md/README checked, synced, aligned or updated — even if they only say "make sure the docs are up to date after the last 5 commits".
argument-hint: <num-commits> [feature name or short description]
effort: high
---

# Align docs and context after a big feature

Arguments: `$ARGUMENTS`

- **N** (number of commits) = the first argument (`$0`). If it is missing or not a positive integer, take N from the user's message ("last 5 commits"). If there is still none, show `git log --oneline -n 15` and ask the user for N. Do not guess.
- **Feature** = the rest of the arguments, if any. Use it to name the feature and as search terms in Phase 2. If empty, infer the name from the commit subjects and confirm it in Phase 1.

The user finished a feature delivered in the last **N** commits. Goal: every doc and context file accurately describes the code as it is now.

**The operator scripts in `scripts/job/` count as documentation.** They are the executable form of how a human operates the factory: each one encodes which stage an action is legal in, which flow it targets, the exact commands to run next, and the warnings and follow-up advice it prints. So they can go stale like a note, and they are checked and fixed like one: against the CLI (`factory/cli.py`), the workflows' waits and signals, and the map in `Human actions.md` (which they must agree with, in both directions). A feature that changes a stage, signal, flow, label, CLI command or exit code is not aligned until the scripts say the same thing. Accuracy is the top priority — a wrong doc is worse than a missing one, because agents and people act on it.

Work in three phases. Phases 1 and 2 end with a hard stop for the user's approval: a wrong scope makes everything after it wrong, and it is cheap for the user to correct now.

## Phase 1 — Confirm the commit scope (stop and wait)

1. Run `git log --oneline -n <N>` (plus `git log -n <N> --stat --format='%h %s'` for the file list).
2. Show the user a short table: short hash, subject, and number of files touched. Flag anything that looks unrelated to the feature (e.g. a doc-only or unrelated fix commit) and anything just outside the range that looks related.
3. **Stop.** Ask the user to approve or correct the range. Do not continue until they answer. End the approval request with this line, verbatim, as a reminder to yourself for the next phase: *"Next, in Phase 3: fan out Haiku 5.5 subagents (`model: "haiku"`) by default; Sonnet 5.5 (`model: "sonnet"`) only where 3c/3d's tier rule says so; I do none of the survey or validation myself."*

## Phase 2 — Identify the feature's tasks and PRDs (stop and wait)

Find the planning notes for this feature in the vault (`features/temporal_factory/`):

- Notes touched by the approved commits (`git diff --name-only <first>^..<last> -- features/`).
- Untracked or modified notes in `git status` that relate to the feature (often new PRDs/tasks not yet committed).
- `scripts/job/*.sh` and `scripts/job/lib.sh`, if the feature touches a human wait, signal, stage, flow or CLI command (treat them as docs to update, not just code).
- `Tasks/*.md` whose name or content matches the feature's terms, and their `status:` frontmatter.
- `PRD - *.md` notes and `Workflows/` notes matching the feature.

Present two lists — **new** notes and **updated** notes — each with path, status (for tasks), and one line on why it belongs. Also note tasks that look done in code but aren't marked `status: done`, or vice versa.

**Stop.** Ask the user to approve or correct the list. Do not continue until they answer. End the approval request with this line, verbatim, as a reminder to yourself for the next phase: *"Next, in Phase 3: fan out Haiku 5.5 subagents (`model: "haiku"`) by default; Sonnet 5.5 (`model: "sonnet"`) only where 3c/3d's tier rule says so; I do none of the survey or validation myself."*

## Phase 3 — Survey with efficient fan-out and align the docs

### 3a. Build the inventory
From the approved commits and notes, list:
- **Code facts that changed**: new/renamed modules, functions, config keys, labels, flows, activities, queues, CLI commands, scripts (including `scripts/job/*.sh` and `scripts/job/lib.sh`), env vars, artifacts.
- **Docs to check**: every nested `CLAUDE.md`, every nested `README.md`, `features/temporal_factory/Pipeline flow.md`, the `Workflows/` notes, `Known limitations/` (and its README index), the approved tasks/PRDs, `Human actions.md` (the human-action map and script table), and the operator scripts: `scripts/job/*.sh` (usage text, stage guards, printed consequences and follow-ups) and `scripts/job/lib.sh` (`next_commands`, `detect_flow`, `require_stage`). The scripts are docs, so a script that disagrees with the code is a `doc wrong` finding.
- **Temporal setup decisions**: if `.claude/skills/align-temporal-setup-decisions/scripts/note_changes.sh files <first>^` lists any file, the note `Temporal setup decisions.md` is out of this skill's scope: run `/align-temporal-setup-decisions <first>^` after this skill finishes.

### 3b. Fan out Haiku 5.5 for simple questions (the bulk of the work)
Fanning out Haiku 5.5 subagents efficiently is the core of this skill: they are cheap and fast, so use many of them in parallel, each with one narrow, factual question, rather than a few agents with broad ones. Launch them all in a single message (`Agent` with `model: "haiku"`, `subagent_type: "Explore"` or `general-purpose`).

Good Haiku questions are checkable by reading a few files:
- "Does `factory/activities/CLAUDE.md` mention activity X? Does activity X exist in `factory/activities/`? Quote both."
- "List every label in `factory/config.json` and every label in README `## Labels`. Report differences."
- "Does `Workflows/<flow>.md` list the same stages, in order, as `factory/workflows/<flow>.py`? Quote the lines."
- "Treat `scripts/job/` as the doc side. For each script, quote its `require_stage` stages. Quote `WAITING_FOR` in `factory/cli.py`, and the waits in `factory/workflows/steps/intake.py` and `steps/human.py`. Report any stage where the script, the CLI and the workflow disagree."
- "Read `scripts/job/<script>`: quote every consequence, warning and follow-up line it prints and its usage text. Does each still describe what `factory/cli.py` and the flow actually do (e.g. what reject does in each flow, what `merged` requires)? Cite both sides."
- "List the issue-driven flows and their workflow-id prefixes in `factory/workflows/registry.py`, and the flow labels in `factory/config.json`. Does `scripts/job/lib.sh` `detect_flow` (via `cli runs`), `scripts/job/pending.sh` (which hardcodes the prefixes) and `Human actions.md` cover the same set?"
- "Does every row of `Human actions.md` name a script that exists in `scripts/job/`, and does every 👨‍💻 edge in `Issue lifecycle.md` map to a row?"
- "Is task `<note>` marked done? Is the behaviour it describes present in the code? Cite file:line."

Require every answer to include **evidence**: file paths, line numbers and short quotes for both the doc side and the code side, plus a verdict: `aligned` / `doc outdated` / `doc missing` / `doc wrong`. Answers without evidence are not usable.

Keep efficiency in mind when fanning out Haiku 5.5: one question per agent, give each the exact file paths to read so it doesn't search, and batch all independent questions into the same turn instead of waiting between waves.

### 3c. Sonnet 5.5 for hard questions only
Use Sonnet 5.5 subagents (`model: "sonnet"`) only for questions needing reasoning across many files: end-to-end flow behaviour, routing/state transitions, whether a diagram matches the real control flow, whether a known limitation was resolved by the change, and any change to a flow's human waits, signals or the `next_commands` table in `scripts/job/lib.sh` (a workflow ↔ CLI ↔ script ↔ map question). Before launching one, state in one line why Haiku can't answer it; if you can't, use Haiku. Same evidence requirement.

### 3d. Validate the findings, tiered
Validation re-checks every Haiku mismatch (and a sample of the `aligned` answers) in parallel. Give each validator the original question and the answer with its evidence; ask it to re-check the cited lines and return `confirmed` / `rejected` with its own evidence. Drop rejected findings. Pick the validator model per finding:
- **Haiku 5.5** (a second, independent agent) for quote-level findings, where the doc line and the code line can be compared directly, and for the `aligned` sample.
- **Sonnet 5.5** only for findings that rest on behaviour or reasoning across files, or whose fix changes a prompt or code (a fix to a `scripts/job/` script changes behaviour, not only text, so it goes here).

Don't re-check findings yourself instead: the session may run on a costly model (e.g. Opus), so all survey and validation work goes to subagents with an explicit `model`. Narrow questions matter more than a stronger model: Haiku's main risk is a missed mismatch reported as `aligned`, which validation of flagged findings can't catch.

### 3e. Report, then edit
1. Show the user a table of confirmed findings: doc file, what's wrong, what the code says (file:line), proposed fix.
2. After the user agrees (or if they already said to just fix), apply the edits. Follow the repo's rules: keep CLAUDE.md/README minimal, record gaps in `Known limitations/` (not in context files), update `Workflows/` notes and `Pipeline flow.md` for flow changes, and set task `status:` correctly. Fix a stale `scripts/job/` script like any doc, keeping it minimal: change only what disagrees with the code, run `bash -n` on it, and update the `Human actions.md` row if the script's behaviour changed. If a script and `Human actions.md` disagree, decide from the code which is right, and fix the other.
3. Re-run a small Haiku fan-out over just the edited files (scripts included) to confirm each fix now matches the code.
4. Summarise: files changed, findings left open, and anything needing the user's decision. Don't commit unless asked.
