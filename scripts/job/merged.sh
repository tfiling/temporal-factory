#!/usr/bin/env bash
# Tell a needs-human job its PR was merged. Signals only once GitHub says MERGED.
# Usage: scripts/job/merged.sh <issue> [--merge] [--flow <name>] [--yes]
#   --merge  merge the PR first, with the configured merge method
usage() { echo "usage: scripts/job/merged.sh <issue> [--merge] [--flow <name>] [--yes]"; }
source "$(dirname "$0")/lib.sh"
MERGE=0
args=()
for a in "$@"; do [ "$a" = "--merge" ] && MERGE=1 || args+=("$a"); done
parse_common ${args[@]+"${args[@]}"}; set -- ${ARGS[@]+"${ARGS[@]}"}
[ $# -eq 1 ] || { usage >&2; exit 1; }
ISSUE="$1"
detect_flow
require_stage needs-human
[ -n "$PR_URL" ] || die "the $FLOW job for $ISSUE has no PR yet; nothing to merge"

pr_state() { json_get "$(gh pr view "$PR_URL" --json state)" 'd["state"]'; }
if [ "$MERGE" -eq 1 ]; then
  METHOD="$(json_get "$(docker compose exec -T worker cat /app/factory/config.json)" 'd["merge_method"]')"
  confirm "Merge $PR_URL with --$METHOD?"
  gh pr merge "$PR_URL" "--$METHOD"
fi
STATE="$(pr_state)"
[ "$STATE" = MERGED ] || die "$PR_URL is $STATE, not MERGED. Merge it on GitHub (or use --merge), then run this again."
factory_cli merged "$ISSUE" --flow "$FLOW"
echo "sent merged to the $FLOW job for $ISSUE"
