# Temporal Factory

A software factory built on [Temporal](https://temporal.io): durable workflows that take an issue labeled `factory` (or `factory:quick-fix` for small fixes; GitHub, or one Linear team), produce code changes, and deliver them as a merged PR on the configured repo. It is a Temporal port of [`examples/software-factory-claude-code-v2`](examples/software-factory-claude-code-v2/README.md): workflow code replaces the LLM orchestrator, and each agent is an activity running Claude via the Claude Agent SDK.

`issue` → intake → route → spec → [build → gate → review]* → approve → merge

## Docs (Obsidian vault: `features/temporal_factory/`)
- [Pipeline flow](features/temporal_factory/Pipeline%20flow.md) — flows, dispatch, shared steps, task queues; one note per flow in `Workflows/`
- [Temporal setup decisions](features/temporal_factory/Temporal%20setup%20decisions.md) — server stack, worker queues, workflow and retry design
- [Issue lifecycle](features/temporal_factory/Issue%20lifecycle.md) — state diagram of labels · Linear status · PR, and the human actions that move it
- [Human actions](features/temporal_factory/Human%20actions.md) — every human action on a job, its legal stage and footguns; the `scripts/job/` wrappers
- [docker compose setup](features/temporal_factory/docker%20compose%20setup.md) — services, startup order, volumes
- [First run](features/temporal_factory/Archive/First%20run.md) (archived) — first end-to-end run (`tfiling/barav_poc` #1 → PR #2), issues fixed, observed limits
- [Known limitations](features/temporal_factory/Known%20limitations/README.md) — tech debt, gaps and limitations (e.g. PRs merged on GitHub need `factory.cli merged <issue>`)
- Feature PRDs also live in the vault.

## Labels
Create these in the tracker before the first run; the factory never creates labels, and every job fails until all exist (`cli tracker-check` lists any `MISSING`). On GitHub: `gh label create <name> --repo <TARGET_REPO>`; on Linear: team or workspace labels, outside label groups.
- `factory`: run the `implement` flow.
- `factory:quick-fix`: run the `quick-fix` flow (wins over `factory`; a hand-off swaps it for `factory`).
- `factory:needs-info`, `factory:needs-human`: set by the factory while a job waits for the author or a human.

Names come from `config.json` (`labels`, `flows`); who adds and removes each: [Pipeline flow](features/temporal_factory/Pipeline%20flow.md#Labels); how they change together: [Issue lifecycle](features/temporal_factory/Issue%20lifecycle.md).

## Run (Docker only)
Shortcuts in `scripts/` (any directory): `up.sh` (build/restart), `test.sh` (tests the working tree, no rebuild), `dry-run.sh [base]`, `cli.sh <command>`, `reset-temporal.sh [--inspect] [--yes]` (reports leftovers that may be factory bugs, then stops the stack and wipes Temporal's database; run it after workflows, before code changes). `dry-run.sh` and `cli.sh` start the worker if it's down and warn when it is behind the working tree (or the CLI image); only builds run from `scripts/` record the version. Before rebuilding with code changes, drain or terminate every workflow (queue included): the code has no replay safety. Underlying commands:
```
cp .env.example .env        # CLAUDE_CODE_OAUTH_TOKEN (or ANTHROPIC_API_KEY), GH_TOKEN, TARGET_REPO, LINEAR_API_KEY (Linear only)
docker compose up -d --build
docker compose run --rm worker python -m factory.cli queue          # run every issue labeled `factory` or `factory:quick-fix`
docker compose run --rm worker python -m factory.cli queue-status   # jobs, stages, cost
docker compose run --rm worker python -m factory.cli run <issue>    # or run a single issue
docker compose run --rm worker python -m factory.cli status <issue>  # issue commands take --flow <name> (default implement)
docker compose run --rm worker python -m factory.cli dry-run [base] [--json]   # checks on up-to-date main, throwaway worktree
docker compose run --rm worker pytest                                # tests the built image
docker compose run --rm worker python -m factory.cli tracker-check   # tracker config, operator, labels
echo "do X instead" | docker compose run --rm -T worker python -m factory.cli feedback <issue>   # also: reject (stdin); merged, replied (no text)
```
- The queue polls the tracker (`config.json` `tracker`) every 60s, caps working jobs at `concurrency`, and nudges a needs-info job when the author (or the operator) replies.
- `<issue>` is `12`/`#12` on GitHub, `12`/`BAR-12` on Linear; Linear needs the factory labels and the Linear GitHub integration ([Pipeline flow](features/temporal_factory/Pipeline%20flow.md#Issue%20trackers)).
- An escalated job (`needs-human`) waits for `feedback`, `reject`, or `merged`. The CLI refuses `feedback` outside `needs-human` and `reject` outside `needs-info`/`needs-human`.
- Temporal UI: http://localhost:8080. Checks run `checks_cmd` (default `bash /app/checks.sh`: the target repo's pnpm `test:all`, npm or pytest tests, with Postgres from the `test-postgres` service as `TEST_DATABASE_URL` and no Docker); override with `FACTORY_CHECKS_CMD`. A checks run over 30 min stops the build and escalates it.
- Job state lives in the `factory-data` volume (`/data`, clone at `/data/repo`); `docker compose down -v` deletes it. Jobs fail while `/data/repo` is a clone of another repo, so move it aside after changing `TARGET_REPO`.
