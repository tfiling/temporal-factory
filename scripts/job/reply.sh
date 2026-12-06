#!/usr/bin/env bash
# Help with a needs-info job: the answer goes on the issue itself; --nudge makes the job resume now.
# Usage: scripts/job/reply.sh <issue> [--nudge] [--flow <name>] [--yes]
usage() { echo "usage: scripts/job/reply.sh <issue> [--nudge] [--flow <name>] [--yes]"; }
source "$(dirname "$0")/lib.sh"
NUDGE=0
args=()
for a in "$@"; do [ "$a" = "--nudge" ] && NUDGE=1 || args+=("$a"); done
parse_common ${args[@]+"${args[@]}"}; set -- ${ARGS[@]+"${ARGS[@]}"}
[ $# -eq 1 ] || { usage >&2; exit 1; }
ISSUE="$1"
detect_flow
require_stage needs-info
echo "$FLOW job for $ISSUE is waiting for the author. Answer by commenting on the issue; the queue notices and resumes the job."
echo "On Linear, a comment that starts with '### Factory' is treated as the factory's own and ignored."
[ "$NUDGE" -eq 1 ] || { echo "To resume without waiting for the poll: scripts/job/reply.sh $ISSUE --nudge"; exit 0; }
confirm "Send 'replied' now? This bypasses the concurrency cap and doesn't check that you commented."
factory_cli replied "$ISSUE" --flow "$FLOW"
echo "sent replied to the $FLOW job"
