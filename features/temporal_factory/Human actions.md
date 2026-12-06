---
type: architecture
status: current
created: 2026-12-06
tags: [architecture, human, cli, scripts]
related: "[[Issue lifecycle]]"
---

# Human actions

Every job-level action a human takes on a running job, the state it's legal in (see [[Issue lifecycle]]), how it's done today, and the mistake it invites. The scripts in `scripts/job/` (below, [[cli_wrapper_scripts]]) wrap these actions with stage guards; "How today" is the raw command they replace. Setup and stack operations (env, labels, deploy, reset) are out of scope. Abandoning a stuck job is designed with the rejection flows: [[Abandon a stuck job]].

## Map

| # | Action | State | How today | Footgun | Source |
|---|---|---|---|---|---|
| 1 | Submit an issue to a flow | idle | add `factory` or `factory:quick-fix` in the tracker | quick-fix wins if both are set; relabeling a **rejected or merged** issue starts nothing (the queue never reuses a completed run id); a relabel mid-job is blocked by the one-job guard; `cli run` bypasses the queue and can restart a completed run | Issue lifecycle#Assumptions, Pipeline flow#Dispatch, `queue.py:91` |
| 2 | Check a job | any | `cli status <issue> --flow X` | you have to know the flow; a handed-off quick-fix now lives under `factory-job-<key>`; a wrong id gives a traceback | Pipeline flow#Dispatch, `cli.py:94` |
| 3 | Answer needs-info | needs-info | comment on the issue; the queue nudges | on Linear an operator reply starting `### Factory` is ignored; `cli replied` bypasses the cap and isn't stage-checked | Linear factory-comment detection, CLI reply bypasses the cap |
| 4 | Send feedback | needs-human | `echo … \| docker compose run -T … cli feedback <issue> --flow X` | stdin only; wrong flow → traceback | `cli.py:36` |
| 5 | Reject | needs-info / needs-human | same, with `reject` | implement: terminal; quick-fix: "not a quick fix", which discards the PR and moves the issue to implement; Linear isn't set to Canceled | Quick-fix#Rejection, Issue lifecycle#Assumptions |
| 6 | Approve and merge the PR by hand | needs-human with a PR | merge on GitHub, then `cli merged` | merging isn't detected, so the job waits forever; **`merged` isn't stage-checked**: sent early, it fires at the next wait and marks an unmerged job merged | Merge by hand, Signals fire late |
| 7 | Close or cancel the issue after a reject, or with no Linear integration | rejected / merged | in the tracker | the factory never sets Linear states | Linear needs the GitHub integration |
| 8 | Get a rejected issue reconsidered | rejected | open a new issue that links the old one | relabeling does nothing | Implement, Intake REJECT |

Actions 3 (the comment itself), 7 and 8 stay in the tracker; the scripts print the follow-up.

## Scripts (`scripts/job/`)

| ID | Script | Covers | Behavior and guards |
|---|---|---|---|
| S1 | `submit.sh <issue>` | #1, #8 | Runs `cli flow <issue>`, which deduces the flow from the issue's labels with `flow_for_labels`. If both labels are set, it says quick-fix wins. No flow label → refuses and lists the valid labels with how to add one. Then `cli runs <issue>`: an open run of any flow → prints it and points to `status.sh`; a completed run of the deduced flow → refuses with the "open a new issue that links this one" advice; a failed/terminated run, or none → checks that the queue is running (`queue-status`) and prints "the queue will start `<flow>` on its next poll", then `status.sh <issue>` to follow. **Never starts the job itself** (`cli run` is invisible to the queue and can restart completed runs) |
| S2 | `status.sh <issue>` | #2 | Detects the flow; prints stage, round, waits, PR, cost and the exact next `scripts/job/…` commands valid in that stage |
| S3 | `reply.sh <issue> [--nudge]` | #3 | Requires needs-info. Reminds you to answer on the issue (warns about the `### Factory` prefix on Linear). `--nudge` sends `replied` after a confirmation that names the cap bypass |
| S4 | `feedback.sh <issue> <file>` | #4 | Detects the flow; requires needs-human. The only input is a path to a file with the feedback: no inline text, stdin or editor. The path is resolved to an absolute path **before** `lib.sh` changes directory. Refuses a missing path, a path that isn't a readable regular file, or whitespace-only content. Pipes the file into `cli feedback` |
| S5 | `reject.sh <issue> [reason\|-]` | #5, #7 | Requires needs-info or needs-human. Reason from an argument, `-` (stdin) or `$EDITOR`; empty is refused. Before confirming, prints the flow-specific consequence (implement: terminal; quick-fix: PR closed, issue moves to implement). Afterwards prints the tracker follow-up (cancel the Linear issue) |
| S6 | `merged.sh <issue> [--merge]` | #6 | Requires needs-human and a `pr_url`. Sends `merged` only once `gh pr view <pr_url> --json state` says MERGED. `--merge` first runs `gh pr merge --<merge_method>` after confirming, then checks the state and signals |
| S7 | `pending.sh [--apply-merged]` | #3–6 | Lists needs-info and needs-human jobs from `queue-status --json`, each with its flow, stage, PR and PR state, and the exact next command. Flags PRs already merged on GitHub; `--apply-merged` runs `merged.sh` for each after confirming. The waited time isn't shown: `status` has no stage timestamp |

