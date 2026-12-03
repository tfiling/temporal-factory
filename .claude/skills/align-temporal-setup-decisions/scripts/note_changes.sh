#!/usr/bin/env bash
# Changes that may affect "Temporal setup decisions.md". Always exits 0.
#
#   note_changes.sh paths                 watched paths, read from the note's backticked paths
#   note_changes.sh files  [base] [--unseen]  changed files to check (watched, or Temporal keywords in the diff)
#   note_changes.sh diff   [base]         the diff of those files
#   note_changes.sh base                  the stored base ("none" if unset)
#   note_changes.sh mark-checked          remember the current changes as checked (no update needed)
#   note_changes.sh mark-aligned          the note now matches HEAD: base=HEAD, forget checked changes
#
# base defaults to the stored base, else HEAD (uncommitted changes only).
# The whitelist is the note itself, so it changes whenever the note does.

ROOT="${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel 2>/dev/null)}"
cd "$ROOT" 2>/dev/null || { echo "note_changes: not in the repo"; exit 0; }

NOTE="features/temporal_factory/Temporal setup decisions.md"
STATE=".claude/state/temporal-note"
KEYWORDS='temporalio|RetryPolicy|task_queue|_timeout|heartbeat|workflow\.defn|activity\.defn|continue_as_new|WorkflowIDReusePolicy|ParentClosePolicy|temporalio/|dynamicconfig'
CODE_FILES='\.(py|ya?ml|json|toml|sh)$|(^|/)Dockerfile$|\.env\.example$'

stored_base() { [ -s "$STATE/base" ] && cat "$STATE/base" || echo none; }

pick_base() {
  local b="$1"
  [ -z "$b" ] && b="$(stored_base)"
  [ "$b" = none ] && b=HEAD
  git rev-parse --verify -q "$b^{commit}" >/dev/null || { echo "note_changes: unknown base '$b'" >&2; b=HEAD; }
  echo "$b"
}

watched_paths() {
  [ -f "$NOTE" ] || return 0
  local all; all="$(git ls-files | grep -Ev "^(examples|tests|features)/")"
  grep -o '`[^`]*`' "$NOTE" | tr -d '`' | sed -E 's/:[A-Za-z_0-9]+$//' | sort -u |
  while IFS= read -r t; do
    case "$t" in *' '*|'') continue ;; esac
    if [ -e "$t" ]; then echo "${t%/}"; continue; fi
    case "$t" in */*|*.py|*.yml|*.yaml|*.json|*.toml|Dockerfile) ;; *) continue ;; esac
    printf '%s\n' "$all" | grep -E "(^|/)${t//./\\.}(/|$)" | sed -E "s#^(.*(^|/)${t//./\\.}).*#\1#"
  done | sort -u
}

changed_files() {  # all changed files since base, incl. untracked
  { git diff --name-only "$1" --; git ls-files --others --exclude-standard; } | sort -u
}

file_diff() {  # $1 base, $2 file
  if git ls-files --error-unmatch -- "$2" >/dev/null 2>&1; then git diff "$1" -- "$2"
  else git diff --no-index -- /dev/null "$2" 2>/dev/null; fi
}

fingerprint() { file_diff "$1" "$2" | git patch-id --stable | cut -d' ' -f1; }

relevant_files() {  # $1 base, $2 --unseen?
  local base="$1" watched f
  watched="$(watched_paths)"
  changed_files "$base" | while IFS= read -r f; do
    [ "$f" = "$NOTE" ] && continue
    case "$f" in features/*|.claude/*|examples/*|tests/*) continue ;; esac
    hit=""
    while IFS= read -r w; do
      [ -n "$w" ] && { [ "$f" = "$w" ] || [ "${f#"$w"/}" != "$f" ]; } && { hit=1; break; }
    done <<< "$watched"
    if [ -z "$hit" ] && printf '%s' "$f" | grep -Eq "$CODE_FILES"; then
      file_diff "$base" "$f" | grep -E '^[+-]' | grep -Eq "$KEYWORDS" && hit=1
    fi
    [ -z "$hit" ] && continue
    if [ "$2" = --unseen ] && [ -s "$STATE/seen" ]; then
      fp="$(fingerprint "$base" "$f")"
      [ -n "$fp" ] && grep -qx "$fp" "$STATE/seen" && continue
    fi
    echo "$f"
  done
}

cmd="${1:-files}"; shift || true
case "$cmd" in
  paths) watched_paths ;;
  base) stored_base ;;
  files)
    b=""; u=""
    for a in "$@"; do [ "$a" = --unseen ] && u=--unseen || b="$a"; done
    relevant_files "$(pick_base "$b")" "$u" ;;
  diff)
    base="$(pick_base "${1:-}")"
    echo "# base: $base ($(git log -1 --format='%h %s' "$base"))"
    files="$(relevant_files "$base")"
    [ -z "$files" ] && { echo "# no relevant changes"; exit 0; }
    while IFS= read -r f; do file_diff "$base" "$f"; done <<< "$files" ;;
  mark-checked)
    mkdir -p "$STATE"
    base="$(pick_base "")"
    if [ -z "$(git status --porcelain)" ]; then
      git rev-parse HEAD > "$STATE/base"; : > "$STATE/seen"
    else
      relevant_files "$base" | while IFS= read -r f; do fingerprint "$base" "$f"; done >> "$STATE/seen"
      sort -u -o "$STATE/seen" "$STATE/seen"
    fi
    echo "checked" ;;
  mark-aligned)
    mkdir -p "$STATE"; git rev-parse HEAD > "$STATE/base"; : > "$STATE/seen"
    # uncommitted changes were part of the alignment: don't flag them again
    relevant_files HEAD | while IFS= read -r f; do fingerprint HEAD "$f"; done > "$STATE/seen.tmp"
    mv "$STATE/seen.tmp" "$STATE/seen"
    echo "aligned at $(cat "$STATE/base")" ;;
  *) echo "note_changes: unknown command '$cmd'" ;;
esac
exit 0
