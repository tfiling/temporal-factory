# Shared helpers for scripts/job/*.sh. Source it; it sources ../lib.sh, which cd's to the repo root.
# Typical script:  source lib.sh; parse_common "$@"; set -- ${ARGS[@]+"${ARGS[@]}"}; ISSUE=$1; detect_flow; require_stage ...
ORIG_PWD="$PWD"  # before ../lib.sh changes directory, so relative file arguments still resolve
source "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

# Absolute path of a file argument as the user typed it (relative to where the script was started).
abspath() {
  local f="$1" dir
  dir="$(cd "$ORIG_PWD" && cd "$(dirname "$f")" 2>/dev/null && pwd)" || return 1
  echo "$dir/$(basename "$f")"
}

# json_get <json> <python-expr>: evaluate the expression with `d` = the parsed JSON, in the worker container
# (the host has no python/jq). The result is printed.
json_get() {
  docker compose exec -T worker python -c \
    'import json, sys; d = json.loads(sys.stdin.read()); print(eval(sys.argv[1], {"d": d}))' "$2" <<<"$1"
}

# Run the factory CLI and capture stdout in OUT, its exit code in RC (never aborts the script).
cli_capture() {
  RC=0
  OUT="$(factory_cli "$@")" || RC=$?
}

# parse_common "$@": sets FLOW (--flow), YES (--yes); the other arguments go to ARGS. -h prints usage().
FLOW="" YES=0 ARGS=()
parse_common() {
  ARGS=()
  while [ $# -gt 0 ]; do
    case "$1" in
      -h|--help) usage; exit 0 ;;
      --yes) YES=1 ;;
      --flow) [ $# -ge 2 ] || die "--flow needs a name"; FLOW="$2"; shift ;;
      *) ARGS+=("$1") ;;
    esac
    shift
  done
}

# detect_flow: sets FLOW to the one flow with a RUNNING workflow for $ISSUE. --flow overrides.
detect_flow() {
  [ -z "$FLOW" ] || return 0
  cli_capture runs "$ISSUE"
  [ "$RC" -eq 0 ] || die "cannot list runs for $ISSUE (exit $RC)"
  local running count
  running="$(json_get "$OUT" '" ".join(r["flow"] for r in d if r["status"] == "RUNNING")')"
  count="$(wc -w <<<"$running" | tr -d ' ')"
  if [ "$count" -eq 1 ]; then FLOW="$running"; return 0; fi
  echo "$(json_get "$OUT" '"\n".join("  %s: %s (%s)" % (r["flow"], r["status"], r["workflow_id"]) for r in d)')" >&2
  if [ "$count" -eq 0 ]; then die "no running job for $ISSUE"; fi
  die "more than one running job for $ISSUE; pick one with --flow <name>"
}

# next_commands <stage> <pr_url|"">: the scripts that make sense in that stage.
next_commands() {
  local stage="$1" pr="${2:-}" s=scripts/job
  case "$stage" in
    needs-info)
      echo "  $s/reply.sh $ISSUE            answer on the issue, then let the queue nudge (or --nudge)"
      echo "  $s/reject.sh $ISSUE <reason>  reject the issue" ;;
    needs-human)
      echo "  $s/feedback.sh $ISSUE <file>  send feedback; the builder tries again"
      echo "  $s/reject.sh $ISSUE <reason>  reject the issue"
      [ -z "$pr" ] || echo "  $s/merged.sh $ISSUE           after merging the PR on GitHub" ;;
    *) echo "  $s/status.sh $ISSUE           nothing to do in '$stage'; check again later" ;;
  esac
}

# load_status: queries the job (flow in FLOW); sets STATUS_JSON, STAGE, PR_URL, or dies.
load_status() {
  cli_capture status "$ISSUE" --flow "$FLOW" --json
  [ "$RC" -ne 3 ] || die "no $FLOW job for $ISSUE"
  [ "$RC" -eq 0 ] || die "status failed (exit $RC)"
  STATUS_JSON="$OUT"
  STAGE="$(json_get "$OUT" 'd["stage"]')"
  PR_URL="$(json_get "$OUT" 'd["pr_url"] or ""')"
}

# require_stage <stage…>: load_status, then dies unless the job is in one of the stages.
require_stage() {
  load_status
  local s
  for s in "$@"; do [ "$STAGE" = "$s" ] && return 0; done
  die "$FLOW job for $ISSUE is in '$STAGE', not $*. Valid now:"$'\n'"$(next_commands "$STAGE" "$PR_URL")"
}

# confirm <message>: asks on the terminal; --yes skips it. Without a terminal it dies instead of exiting silently.
confirm() {
  [ "$YES" -eq 1 ] && return 0
  local answer
  { : </dev/tty; } 2>/dev/null || die "no terminal to confirm on; use --yes"
  read -r -p "$1 [y/N] " answer </dev/tty
  [[ "$answer" =~ ^[Yy]$ ]] || die "aborted"
}

# read_text <arg>: sets TEXT from the argument, from stdin when it is "-", or from $EDITOR when empty.
# In the editor, lines starting with # are dropped. Dies on empty text.
read_text() {
  local arg="${1:-}" tmp
  if [ "$arg" = "-" ]; then
    TEXT="$(cat)"
  elif [ -n "$arg" ]; then
    TEXT="$arg"
  else
    [ -n "${EDITOR:-}" ] || die "no reason given and \$EDITOR is not set"
    tmp="$(mktemp)"
    printf '\n# Write the text above. Lines starting with # are ignored. An empty text aborts.\n' >"$tmp"
    "$EDITOR" "$tmp" </dev/tty >/dev/tty || { rm -f "$tmp"; die "editor failed"; }
    TEXT="$(grep -v '^#' "$tmp" || true)"
    rm -f "$tmp"
  fi
  grep -q '[^[:space:]]' <<<"$TEXT" || die "empty text"
}

# gh <args…>: the GitHub CLI inside the worker container (it isn't installed on the host).
gh() { docker compose exec -T worker gh "$@"; }
