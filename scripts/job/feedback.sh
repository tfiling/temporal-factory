#!/usr/bin/env bash
# Send feedback from a file to a needs-human job; the builder tries again.
# Usage: scripts/job/feedback.sh <issue> <file> [--flow <name>]
usage() { echo "usage: scripts/job/feedback.sh <issue> <file> [--flow <name>]  (the file holds the feedback text)"; }
source "$(dirname "$0")/lib.sh"
parse_common "$@"; set -- ${ARGS[@]+"${ARGS[@]}"}
[ $# -eq 2 ] || { usage >&2; exit 1; }
ISSUE="$1"
FILE="$(abspath "$2")" || die "no such file: $2"
[ -e "$FILE" ] || die "no such file: $2"
[ -f "$FILE" ] && [ -r "$FILE" ] || die "not a readable regular file: $2"
grep -q '[^[:space:]]' "$FILE" || die "$2 is empty (whitespace only)"
detect_flow
require_stage needs-human
factory_cli feedback "$ISSUE" --flow "$FLOW" <"$FILE"
