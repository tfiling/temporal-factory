---
type: prd
status: draft
created: 2026-12-03
tags: [prd, web-ui, visibility, human-in-the-loop]
related: "[[Temporal setup decisions]]"
---

# PRD: Pending human decisions view

CLI precursor: `scripts/job/pending.sh` ([[Human actions]]).

Part of the future factory web UI (high-level visibility). By design, human waits have no timeout (see [[Temporal setup decisions]], "Human interaction through signals"): jobs keep waiting with no timeout, but people can see who is waiting on whom and act on them.

## Problem
Jobs wait for people with `workflow.wait_condition` and no timeout:
- `needs-info` (`wait_for_author` in `factory/workflows/steps/intake.py`): waits for `author_replied` or `reject`.
- `needs-human` (`wait_for_human` in `factory/workflows/steps/human.py`): waits for `human_feedback`, `reject` or `pr_merged`.

Nothing shows these jobs in one place. They show up only in `queue-status`, the Temporal UI or the tracker labels. Abandoned jobs pile up as open workflows. They hold the issue's workflow ID, and they block deploys, which need every workflow drained first. A PR merged on GitHub without a `merged` signal is a common cause (see [[Merge by hand]]).

## Goal
A web UI page that lists every job waiting on a human, shows how long it has waited and why, highlights stale jobs, and lets the user resolve each one in one click.

## Users
The factory operator, who triages stuck jobs and drains the factory before a deploy.

## Requirements
- **R1 List:** every open workflow in `needs-info` or `needs-human` shows issue (with link), flow, stage, waiting since, time waited, and the PR link when there is one.
- **R2 Why:** each row shows what the job waits for: for `needs-info`, the questions posted to the author; for `needs-human`, the gate/review summary that escalated it.
- **R3 Staleness:** rows waiting longer than a threshold (configurable in `factory/config.json`, in days) are marked stale. Sort by time waited, oldest first.
- **R4 Merged-PR detection:** for a `needs-human` row with a PR, show the PR state (open, merged, closed), so jobs whose PR merged outside the factory stand out.
- **R5 Actions:** the same signals the CLI sends today (`replied`, `feedback`, `reject`, `merged`), with a confirm step for `reject`. Which state each action applies in: [[Issue lifecycle#Actors]]. The UI reuses the CLI's signalling code, not a second implementation.
- **R6 Drain view:** a count of open workflows by stage, so the operator can see what blocks a deploy.
- **R7 Data source:** waiting state is read from the workflow (a query, or search attributes for stage and waiting-since), not from tracker labels. Tracker and PR lookups are IO, so they happen outside workflow code.

## Non-goals
- No automatic timeout, auto-reject or `stale` stage. Escalation (comment or ping) could be added later.
- No full web UI. This PRD covers only the pending-decisions page. Shell, auth and hosting belong to the web UI PRD.
- No editing of agent output or job artifacts from the UI.

## Open questions
- Query vs. search attributes: a query needs one call per workflow, while search attributes allow one list call but need registering in the Temporal setup (see [[Temporal setup decisions]]).
- Where "waiting since" comes from: workflow time recorded when the stage starts (new state field) or the stage-change event in history.
- Does the queue's in-memory `jobs` state already have enough for R1, or should the page read Temporal directly?
- Should the UI ever write to the tracker (e.g., post a reminder), or only send signals?

## Done when
- The page lists all waiting jobs with R1–R4 fields and passes a test with fixture workflows in both stages.
- Every action in R5 works from the UI and matches the CLI's result.
- Flow notes in `Workflows/` and [[Pipeline flow]] mention the page where they describe the human waits.
