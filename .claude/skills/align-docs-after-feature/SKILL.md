---
name: align-docs-after-feature
description: Align all docs and context files (Obsidian vault notes under features/temporal_factory/, nested CLAUDE.md files, nested README.md files) with the real code after a big feature landed in the last N commits. Use whenever the user says they finished/completed/delivered a feature, refactor or big change over the last N commits and wants docs, context, PRDs, tasks, flow notes or CLAUDE.md/README checked, synced, aligned or updated — even if they only say "make sure the docs are up to date after the last 5 commits".
argument-hint: <num-commits> [feature name or short description]
effort: high
---

# Align docs and context after a big feature

Arguments: `$ARGUMENTS`

- **N** (number of commits) = the first argument (`$0`). If it is missing or not a positive integer, take N from the user's message ("last 5 commits"). If there is still none, show `git log --oneline -n 15` and ask the user for N. Do not guess.
- **Feature** = the rest of the arguments, if any. Use it to name the feature and as search terms in Phase 2. If empty, infer the name from the commit subjects and confirm it in Phase 1.

The user finished a feature delivered in the last **N** commits. Goal: every doc and context file accurately describes the code as it is now. Accuracy is the top priority — a wrong doc is worse than a missing one, because agents and people act on it.

Work in three phases. Phases 1 and 2 end with a hard stop for the user's approval: a wrong scope makes everything after it wrong, and it is cheap for the user to correct now.

## Phase 1 — Confirm the commit scope (stop and wait)

1. Run `git log --oneline -n <N>` (plus `git log -n <N> --stat --format='%h %s'` for the file list).
2. Show the user a short table: short hash, subject, and number of files touched. Flag anything that looks unrelated to the feature (e.g. a doc-only or unrelated fix commit) and anything just outside the range that looks related.
3. **Stop.** Ask the user to approve or correct the range. Do not continue until they answer.

## Phase 2 — Identify the feature's tasks and PRDs (stop and wait)

Find the planning notes for this feature in the vault (`features/temporal_factory/`):

- Notes touched by the approved commits (`git diff --name-only <first>^..<last> -- features/`).
- Untracked or modified notes in `git status` that relate to the feature (often new PRDs/tasks not yet committed).
- `Tasks/*.md` whose name or content matches the feature's terms, and their `status:` frontmatter.
- `PRD - *.md` notes and `Flows/` notes matching the feature.

Present two lists — **new** notes and **updated** notes — each with path, status (for tasks), and one line on why it belongs. Also note tasks that look done in code but aren't marked `status: done`, or vice versa.

**Stop.** Ask the user to approve or correct the list. Do not continue until they answer.

## Phase 3 — Survey with efficient fan-out and align the docs

### 3a. Build the inventory
From the approved commits and notes, list:
- **Code facts that changed**: new/renamed modules, functions, config keys, labels, flows, activities, queues, CLI commands, scripts, env vars, artifacts.
- **Docs to check**: every nested `CLAUDE.md`, every nested `README.md`, `features/temporal_factory/Pipeline flow.md`, the `Flows/` notes, `Known limitations/` (and its README index), and the approved tasks/PRDs.

### 3b. Fan out Haiku 5.5 for simple questions (the bulk of the work)
Fanning out Haiku 5.5 subagents efficiently is the core of this skill: they are cheap and fast, so use many of them in parallel, each with one narrow, factual question, rather than a few agents with broad ones. Launch them all in a single message (`Agent` with `model: "haiku"`, `subagent_type: "Explore"` or `general-purpose`).

Good Haiku questions are checkable by reading a few files:
- "Does `factory/activities/CLAUDE.md` mention activity X? Does activity X exist in `factory/activities/`? Quote both."
- "List every label in `factory/config.json` and every label in README `## Labels`. Report differences."
- "Does `Flows/<flow>.md` list the same stages, in order, as `factory/flows/<flow>.py`? Quote the lines."
- "Is task `<note>` marked done? Is the behaviour it describes present in the code? Cite file:line."

Require every answer to include **evidence**: file paths, line numbers and short quotes for both the doc side and the code side, plus a verdict: `aligned` / `doc outdated` / `doc missing` / `doc wrong`. Answers without evidence are not usable.

Keep efficiency in mind when fanning out Haiku 5.5: one question per agent, give each the exact file paths to read so it doesn't search, and batch all independent questions into the same turn instead of waiting between waves.

### 3c. Sonnet 5.5 for hard questions
Use Sonnet 5.5 subagents (`model: "sonnet"`) only for questions needing reasoning across many files: end-to-end flow behaviour, routing/state transitions, whether a diagram matches the real control flow, whether a known limitation was resolved by the change. Same evidence requirement.

### 3d. Sonnet 5.5 validates the Haiku answers
For every Haiku answer that reports a mismatch (and a sample of the `aligned` ones), launch Sonnet 5.5 validators in parallel. Give each validator the original question and the Haiku answer with its evidence; ask it to re-check the cited lines and return `confirmed` / `rejected` with its own evidence. Drop rejected findings. This is what makes the cheap, efficient Haiku 5.5 fan-out trustworthy.

### 3e. Report, then edit
1. Show the user a table of confirmed findings: doc file, what's wrong, what the code says (file:line), proposed fix.
2. After the user agrees (or if they already said to just fix), apply the edits. Follow the repo's rules: keep CLAUDE.md/README minimal, record gaps in `Known limitations/` (not in context files), update `Flows/` notes and `Pipeline flow.md` for flow changes, and set task `status:` correctly.
3. Re-run a small Haiku fan-out over just the edited files to confirm each fix now matches the code.
4. Summarise: files changed, findings left open, and anything needing the user's decision. Don't commit unless asked.
