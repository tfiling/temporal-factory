#!/usr/bin/env bash
# Stop hook: if this session changed code the "Temporal setup decisions" note covers,
# and those changes weren't checked yet, ask Claude to run the scoped alignment.
input="$(cat)"
[ "$(printf '%s' "$input" | jq -r '.stop_hook_active // false')" = true ] && exit 0
cd "${CLAUDE_PROJECT_DIR:-.}" || exit 0
NOTE="features/temporal_factory/Temporal setup decisions.md"
# The note is being edited right now: the alignment is already under way.
git status --porcelain -- "$NOTE" | grep -q . && exit 0
files="$(.claude/skills/align-temporal-setup-decisions/scripts/note_changes.sh files --unseen)"
[ -z "$files" ] && exit 0
list="$(printf '%s' "$files" | tr '\n' ',' | sed 's/,$//; s/,/, /g')"
jq -n --arg r "Changed files that the Temporal setup decisions note may cover were not checked yet: $list. Invoke the align-temporal-setup-decisions skill with argument \"scoped\" (Skill tool). It decides whether the note needs an update; most changes need none." \
  '{decision: "block", reason: $r}'
