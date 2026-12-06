#!/usr/bin/env bash
# List jobs waiting on a human (needs-info, needs-human) with the command that moves each one on.
# Usage: scripts/job/pending.sh [--apply-merged] [--yes]
#   --apply-merged  for needs-human jobs whose PR is already MERGED on GitHub, send `merged` (after confirming)
# Only sees jobs the queue started (queue-status); jobs started with `cli run` are not listed.
usage() { echo "usage: scripts/job/pending.sh [--apply-merged] [--yes]"; }
source "$(dirname "$0")/lib.sh"
APPLY=0
args=()
for a in "$@"; do [ "$a" = "--apply-merged" ] && APPLY=1 || args+=("$a"); done
parse_common ${args[@]+"${args[@]}"}
[ ${#ARGS[@]} -eq 0 ] || { usage >&2; exit 1; }

cli_capture queue-status --json
[ "$RC" -eq 0 ] || die "cannot read the queue (is it running? scripts/cli.sh queue)"
# One "<flow> <issue> <stage>" line per waiting job. Flow and issue come from the workflow id
# (<id_prefix>-<issue key>, see factory/workflows/registry.py).
ROWS="$(json_get "$OUT" '"\n".join(
  ("quick-fix " + j["workflow_id"][len("factory-quick-fix-"):] if j["workflow_id"].startswith("factory-quick-fix-")
   else "implement " + j["workflow_id"][len("factory-job-"):]) + " " + j["stage"]
  for j in d["jobs"].values() if j["stage"] in ("needs-info", "needs-human"))')"
[ -n "$ROWS" ] || { echo "Nothing is waiting on a human."; exit 0; }

MERGED_ISSUES=()
while read -r flow issue stage; do
  ISSUE="$issue"
  pr="" state=""
  if [ "$stage" = needs-human ]; then
    cli_capture status "$issue" --flow "$flow" --json
    [ "$RC" -ne 0 ] || pr="$(json_get "$OUT" 'd["pr_url"] or ""')"
    [ -z "$pr" ] || state="$(json_get "$(gh pr view "$pr" --json state 2>/dev/null || echo '{"state":"?"}')" 'd["state"]')"
  fi
  echo "$issue  [$flow]  $stage${pr:+  PR $pr ($state)}"
  next_commands "$stage" "$pr"
  [ "$state" != MERGED ] || { echo "  ^ already merged on GitHub: the job is waiting for the signal"; MERGED_ISSUES+=("$issue:$flow"); }
done <<<"$ROWS"

[ "$APPLY" -eq 1 ] || exit 0
[ ${#MERGED_ISSUES[@]} -gt 0 ] || { echo "No merged PRs to apply."; exit 0; }
confirm "Send 'merged' to: ${MERGED_ISSUES[*]%%:*}?"
for m in "${MERGED_ISSUES[@]}"; do
  bash scripts/job/merged.sh "${m%%:*}" --flow "${m#*:}" --yes
done
