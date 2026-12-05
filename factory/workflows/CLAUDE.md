# Flows
A flow = one `@workflow.defn` class in `workflows/<name>.py`, subclassing `FactoryWorkflow` (`base.py`),
composed from `steps/` (a small flow like `ci_dry_run.py` may call activities directly). Workflow code is
deterministic: no IO, no wall-clock time or random (use `workflow.now()`), only activities.

## Adding a flow
1. Note with a diagram in `features/temporal_factory/Workflows/<Flow>.md` first; add it to the table in `Pipeline flow.md`.
2. `workflows/<name>.py`: set `flow = FlowName.<NAME>`; `run()` sets state (e.g. `self.issue`) and returns `await self.reporting(self._run(...))`; `_run` calls steps. Keep it short.
3. Add a `FlowName` member (`core/models.py`), register it in `registry.py` (`FLOWS`: class, workflow id prefix, `issue_driven` = `run()` takes an `int` issue) and add `flows.<name>` to `config.json`
   (`label` makes the queue start it; first matching entry wins, so list specific flows before `implement`; only issue-driven flows may have a `label`).
4. Tests in `tests/test_<name>_flow.py` with mocked activities (see `tests/test_implement_flow.py`).

## Rules
- Shared state, signals, query, `notify`/`finish` live only in `base.py`; flows don't redefine them.
- Reuse steps; when a flow needs a variant, parametrize the step rather than copying it.
- New stages go in the shared `Stage` enum (`core/models.py`); add them to the queue's WAITING or TERMINAL set if they are.
- Pass through (`workflow.unsafe.imports_passed_through()`) only `factory.activities.*` and `factory.core.*`; import
  other flow modules normally so the sandbox checks them. It doesn't check passed-through code: from activities take
  only activity references, from core only types and pure functions.
- No replay safety: code never changes while workflows run (drain or terminate them before deploying), so change
  activity order, signals and stages freely; never add `workflow.patched` gates or compat code for old histories.
  `implement` uses id `factory-job-<issue key>`
  (`<n>` on GitHub, `<TEAM>-<n>` on Linear, from `QueueIssue.key` / `issue_key`) and its `int` input.
