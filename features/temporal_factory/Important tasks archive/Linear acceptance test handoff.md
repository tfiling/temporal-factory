---
type: handoff
status: done
created: 2026-11-28
tags: [linear, tracker, acceptance-test, handoff]
related: "[[Linear issue tracker]]"
---

# Handoff: Linear tracker manual acceptance test

Paste everything below the line into a new Claude Code session in `/Users/gal/code/temporal_factory`.

---

You are taking over the task in `features/temporal_factory/Tasks/Linear issue tracker.md` (the spec; read all of it first). The code (§3), automated tests (§4) and docs (§6) are implemented but **uncommitted** on `main`. Your job:

1. Run the manual acceptance test (§5) **from scratch, M0 through M13**, guided with the user, exactly as §5 "How to run it" describes: one step at a time, tell the user what to do, wait, check it yourself, record pass/fail with one line of evidence in the note's `### Acceptance results` table.
2. Then the final documentation validation (§7), reporting each check to the user.
3. Then the definition of done (§8): `factory/config.json` back to `"tracker": {"kind": "github"}`, note `status: done`.

Don't commit or push unless the user asks.

## Current state (verified 2026-11-28)

**Factory repo**
- About 45 changed or new files on `main`, uncommitted. `git status` shows them.
- `scripts/test.sh`: 108 passed.
- `factory/config.json` has `"tracker": {"kind": "github"}`. M1 switches it to Linear, as the spec says.
- The worker was rebuilt from the current tree with `scripts/up.sh`.
- Running services: `postgres`, `temporal`, `temporal-ui`, `test-postgres`, `worker`.
- `factory-queue` is **not running**, so terminate it again in M13.
- Temporal holds one failed run, `factory-job-BAR-5`, from an earlier aborted pass. A failed run's id is reusable, so it doesn't block M4 or M5. Older `factory-ci-dry-run-*` runs are completed.

**Target repo**
- `TARGET_REPO=tfiling/barav-logistics` (GitHub). The spec says "barav_logistics"; it's the same repo.
- Main is at `82a8938`, and holds:
  - `prds/1_initial_handoff_from_poc.md`
  - `adrs/ADR-0001-initial-tech-stack.md`
  - `adrs/ADR-0002-local-dev-env-and-parallel-testing.md`
  - `adrs/ADR-0003-docker-free-test-gate.md`, which amends ADR-0002
- No PRs, and no `factory*` GitHub labels yet (see M12).
- `/data/repo` in the worker is a clean clone of barav-logistics. The old `barav_poc` clone and its job folder were deleted.

**`.env`**
- **Don't read `.env`: it is permission-denied in this environment.** The user confirmed its values:
  - `TARGET_REPO=tfiling/barav-logistics`
  - `GH_TOKEN` with access to it
  - `LINEAR_API_KEY`, which works: a real `tracker-check` passed with it earlier
  - `FACTORY_CHECKS_CMD=pnpm install --frozen-lockfile && pnpm test:all`
- Never ask the user to paste the key.

**Linear (team Barav, `BAR`, workspace `barav`)**
- Team labels `factory`, `factory:needs-info` and `factory:needs-human` **already exist**: created in the earlier pass with the user's approval, not in a group. In M0, verify them with `list_issue_labels`; don't recreate them.
- BAR-5, "Implement initial poc spec":
  - status Todo (`unstarted`), no labels, no comments;
  - created by the operator, `galtfilin`.
- BAR-1 to BAR-4 are Linear's onboarding issues with no labels. Ignore them.
- There are no `Smoke:` issues yet.
- **GitHub integration:** the user connected it to barav-logistics but **isn't sure the PR automations are on** (moving the issue while the PR is open, and Done on merge for team BAR). In M0, have the user check team BAR's Git workflow automation settings in Linear and turn on "Done on merge". M6b and M8b depend on it.

**Test gate (already working; don't redesign it)**
- barav-logistics' `pnpm test:all` runs lint, typecheck, unit, integration and E2E without Docker when `TEST_DATABASE_URL` is set. The worker has no Docker, by the user's security decision.
- Worker image:
  - Node 24, pnpm 12.23.0 through corepack;
  - Playwright Chromium (`PLAYWRIGHT_VERSION=1.65.1` build arg in `Dockerfile`, which must match the repo's `@playwright/test`).
- Compose:
  - a `test-postgres` service (Postgres 19, tmpfs);
  - the worker gets `TEST_DATABASE_URL=postgres://test:test@test-postgres:5432/postgres`.
- `checks.sh` runs `pnpm install --frozen-lockfile && pnpm test:all` for pnpm repos.
- `scripts/dry-run.sh` passed in 15s; each stage has one test today.
- For failures inside barav-logistics' test setup, message the Claude session that owns that repo, if it's still listed (`ListAgents`, name like `worktree-isolated-dev-env`). Send the exact command and error output.

## Decisions already made with the user
- **Run BAR-5 for real** (M5–M8b). The user accepts the cost and the **automatic merge into barav-logistics `main`** when the approver approves. Don't re-ask; mention once before M5 that it's starting. BAR-5 is a whole POC: expect intake to rescope it or ask for info, several build rounds, or an escalation (M7).
- **M11: skip.** There's no second Linear user; record "skipped".
- **M12:** barav-logistics has no GitHub labels `factory`, `factory:needs-info` and `factory:needs-human`, so `setup_job`'s label check fails without them. At M12, get the user's approval, then create them with `gh label create -R tfiling/barav-logistics …`, before switching `tracker` back to GitHub. The M12 smoke issue's PR also merges into `main`.

## Changes beyond the spec (check them in §7)
- `ensure_repo` (`factory/activities/github.py`) fails non-retryably when `/data/repo`'s origin isn't `TARGET_REPO`. Before this change, a changed `TARGET_REPO` kept using the old clone silently. It has a test but no doc mention yet. Decide in §7 whether `Pipeline flow.md` or a known-limitation note needs a line.
- The worker image, `test-postgres` and `checks.sh` changes are documented in `README.md` and `docker compose setup.md`. Check that they're accurate in §7.
- **Replay (§8):** the recorded `factory-job-3` history no longer exists on the dev server. Instead, histories recorded from the pre-change code with mocked activities replayed cleanly against the new code. They were: implement happy path, needs-info, feedback and intake reject; the queue and one child. Those files were in a session scratchpad and may be gone. Rerun this only if you change workflow code. The note's `### Progress` says so.

## Practical tips
- `scripts/cli.sh <cmd>` runs the CLI. It prints a staleness warning when the worker is behind the tree, so run `scripts/up.sh` after any code or config change, after telling the user.
- List workflows: `docker compose exec -T worker python -c 'import asyncio; from temporalio.client import Client
async def m():
    c = await Client.connect("temporal:7233")
    async for w in c.list_workflows(): print(w.id, w.status.name)
asyncio.run(m())'`. Fetch a run's history the same way to read activity failures.
- Job files: `docker compose exec worker cat /data/jobs/<job id>/issue.md`. The Linear job id for BAR-5 is `bar-5-implement-initial-poc-spec`.
- Linear MCP server:
  - read-only checks: `get_issue`, `list_comments`, `list_issue_labels`;
  - writes only with the user's approval (none are planned now).
