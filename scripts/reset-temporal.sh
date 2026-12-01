#!/usr/bin/env bash
# Report leftovers that can point to factory bugs, then stop the whole stack and wipe Temporal's database.
# Run it after factory workflows, before changing factory code: the code has no replay safety.
# Keeps the factory-data volume (repo clone, job folders, pnpm store); start again with scripts/up.sh.
# Usage: scripts/reset-temporal.sh [--inspect] [--yes]
#   --inspect  report only, change nothing
#   --yes      don't ask before wiping
source "$(dirname "$0")/lib.sh"
require_env

INSPECT=0 YES=0
for arg in "$@"; do
  case "$arg" in
    --inspect) INSPECT=1 ;;
    --yes) YES=1 ;;
    *) die "unknown option $arg (usage: scripts/reset-temporal.sh [--inspect] [--yes])" ;;
  esac
done

PG_VOLUME=temporal_factory_pg-data
PROJECT="$(docker compose config --format json | sed -n 's/^ *"name": *"\([^"]*\)".*/\1/p' | head -1)"
running() { docker compose ps --status running --services | grep -qx "$1"; }

echo "== Looking for zombie resources"
if ! running temporal && docker volume inspect "$PG_VOLUME" >/dev/null 2>&1; then
  echo "Temporal is down; starting it (not the worker) to inspect its database"
  docker compose up -d --wait temporal >/dev/null
fi

# Temporal, queue, worktrees, branches and worker processes: scripts/zombies.py, run inside the worker image.
if running worker; then
  docker compose exec -T -e WORKER_UP=1 worker python - <scripts/zombies.py || echo "  zombies.py failed"
else
  docker compose run --rm --no-deps -T -e WORKER_UP=0 worker python - <scripts/zombies.py 2>/dev/null ||
    echo "  zombies.py failed (is the worker image built? scripts/up.sh)"
fi

echo "One-off containers (docker compose run):"
oneoff="$(docker ps -a --filter "label=com.docker.compose.project=$PROJECT" \
  --filter label=com.docker.compose.oneoff=True --format '{{.Names}} {{.Status}}')"
if [ -n "$oneoff" ]; then sed 's/^/  [one-off container] /' <<<"$oneoff"; else echo "  none"; fi

echo "Test databases (test-postgres):"
if running test-postgres; then
  dbs="$(docker compose exec -T test-postgres psql -U test -Atc \
    "select datname from pg_database where not datistemplate and datname <> 'postgres'" </dev/null)"
  if [ -n "$dbs" ]; then sed 's/^/  [test database] left by a checks run: /' <<<"$dbs"; else echo "  none"; fi
else
  echo "  test-postgres not running"
fi

[ "$INSPECT" = 1 ] && exit 0

echo
echo "== Wiping: stop every container of the stack, remove volume $PG_VOLUME (all Temporal history)."
echo "   Kept: the factory-data volume. Open workflows above are lost."
if [ "$YES" != 1 ]; then
  read -r -p "Continue? [y/N] " answer
  [[ "$answer" =~ ^[Yy]$ ]] || die "aborted"
fi
if [ -n "$oneoff" ]; then
  docker ps -aq --filter "label=com.docker.compose.project=$PROJECT" --filter label=com.docker.compose.oneoff=True |
    xargs docker rm -f >/dev/null
fi
docker compose down --remove-orphans
if docker volume inspect "$PG_VOLUME" >/dev/null 2>&1; then
  docker volume rm "$PG_VOLUME" >/dev/null
fi
echo "Temporal is stopped and empty. Start a fresh stack with scripts/up.sh"
