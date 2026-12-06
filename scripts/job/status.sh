#!/usr/bin/env bash
# Show a job's stage and what you can do next. Finds the flow by itself.
# Usage: scripts/job/status.sh <issue> [--flow <name>]
usage() { echo "usage: scripts/job/status.sh <issue> [--flow <name>]"; }
source "$(dirname "$0")/lib.sh"
parse_common "$@"; set -- ${ARGS[@]+"${ARGS[@]}"}
[ $# -eq 1 ] || { usage >&2; exit 1; }
ISSUE="$1"
detect_flow
load_status
json_get "$STATUS_JSON" '"%s job for %s\n  stage: %s   round: %s   waits: %s   cost: $%.2f\n  PR: %s" % ("'"$FLOW"'", "'"$ISSUE"'", d["stage"], d["round"], d["waits"], d["cost_usd"], d["pr_url"] or "-")'
echo "Next:"
next_commands "$STAGE" "$PR_URL"
