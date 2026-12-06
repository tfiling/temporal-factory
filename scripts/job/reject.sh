#!/usr/bin/env bash
# Reject a needs-info or needs-human job.
# Usage: scripts/job/reject.sh <issue> [reason|-] [--flow <name>] [--yes]
#   reason  the text; "-" reads stdin; omitted opens $EDITOR
usage() { echo "usage: scripts/job/reject.sh <issue> [reason|-] [--flow <name>] [--yes]"; }
source "$(dirname "$0")/lib.sh"
parse_common "$@"; set -- ${ARGS[@]+"${ARGS[@]}"}
[ $# -ge 1 ] && [ $# -le 2 ] || { usage >&2; exit 1; }
ISSUE="$1"
read_text "${2:-}"
detect_flow
require_stage needs-info needs-human
case "$FLOW" in
  quick-fix) echo "Consequence: the PR is closed and the issue moves to the implement flow (\"not a quick fix\")." ;;
  *) echo "Consequence: the job ends as rejected. This is final; the issue is not retried." ;;
esac
confirm "Reject $FLOW job for $ISSUE?"
printf '%s\n' "$TEXT" | factory_cli reject "$ISSUE" --flow "$FLOW"
echo "Follow-up in the tracker: the factory doesn't change the issue's state; cancel or close it yourself"
echo "(on Linear it stays open). To reconsider later, open a new issue that links this one."
