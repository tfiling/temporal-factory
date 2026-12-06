---
type: acceptance-test
status: todo
created: 2026-12-06
tags: [acceptance, operator-scripts, cli]
related: "[[Human actions]]"
---

# Acceptance test: operator scripts

Live checks for `scripts/job/` and the CLI additions ([[cli_wrapper_scripts]] B1–B4), once they ship.

## Setup
- A scratch issue on the configured tracker, chosen by the operator; the test adds and removes its labels.
- The worker redeployed with the B1 CLI, after draining or terminating every workflow.

## Checks
- S1: no label → refusal listing the labels; both labels → "quick-fix wins"; after a merged run → "open a new issue"; never creates a workflow (`cli runs` before and after).
- S2: shows implement for a handed-off quick-fix; unknown issue → "no job", exit 3, no traceback.
- S3/S4/S5/S6: each refuses outside its stage and prints the next valid command; S4 takes a relative path from a subdirectory; S4 refuses an empty file; S6 refuses while the PR is open.
- `cli merged` / `cli replied` sent directly in the wrong stage are refused.
- A non-interactive run without `--yes` fails with "use --yes".
