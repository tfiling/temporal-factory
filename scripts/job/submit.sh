#!/usr/bin/env bash
# Check that an issue can be picked up by the queue, and say what will happen. Never starts a job itself
# (`cli run` is invisible to the queue and can restart a finished run).
# Usage: scripts/job/submit.sh <issue>
usage() { echo "usage: scripts/job/submit.sh <issue>"; }
source "$(dirname "$0")/lib.sh"
parse_common "$@"; set -- ${ARGS[@]+"${ARGS[@]}"}
[ $# -eq 1 ] || { usage >&2; exit 1; }
ISSUE="$1"

cli_capture flow "$ISSUE" --json
[ "$RC" -ne 3 ] || die "issue $ISSUE has no flow label. Add one in the tracker: \`factory\` (implement) or \`factory:quick-fix\`"
[ "$RC" -eq 0 ] || die "cannot read the issue's labels (exit $RC)"
WANT="$(json_get "$OUT" 'd["flow"]')"
[ "$(json_get "$OUT" 'd["both_set"]')" != True ] || echo "note: both flow labels are set; quick-fix wins. Remove one to choose."

cli_capture runs "$ISSUE"
[ "$RC" -eq 0 ] || die "cannot list runs for $ISSUE (exit $RC)"
RUNNING="$(json_get "$OUT" '", ".join("%s (%s)" % (r["flow"], r["workflow_id"]) for r in d if r["status"] == "RUNNING")')"
if [ -n "$RUNNING" ]; then
  echo "Already running: $RUNNING. Follow it with scripts/job/status.sh $ISSUE"
  exit 0
fi
WANT_STATUS="$(json_get "$OUT" '[r["status"] for r in d if r["flow"] == "'"$WANT"'"][0]')"
WANT_ID="$(json_get "$OUT" '[r["workflow_id"] for r in d if r["flow"] == "'"$WANT"'"][0]')"
case "$WANT_STATUS" in
  COMPLETED) die "the $WANT run for $ISSUE already finished (merged or rejected); the queue never reuses its id. Open a new issue that links this one." ;;
esac

cli_capture queue-status --json
[ "$RC" -eq 0 ] || die "the queue isn't running; start it with: scripts/cli.sh queue"
if [ "$(json_get "$OUT" '"'"$WANT_ID"'" in d["jobs"]')" = True ]; then
  die "the queue still tracks $WANT_ID (a terminated run never reports back), so it won't start the issue again. Reset it (scripts/reset-temporal.sh) when no jobs are running."
fi
echo "OK: the queue will start the $WANT flow for $ISSUE on its next poll."
echo "Follow it with: scripts/job/status.sh $ISSUE --flow $WANT"
