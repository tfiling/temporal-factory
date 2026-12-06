import pytest

from factory.core.config import load_config
from factory.core.parsing import body_after_header, header, section
from factory.core.routing import route


def test_route_merges_risk_and_surfaces():
    cfg = load_config()
    assert route(cfg, "low", []) == {"code": "haiku"}
    assert route(cfg, "high", ["ui", "security"]) == {
        "code": "sonnet", "ux": "sonnet", "ui": "haiku", "security": "opus"}


def test_route_rejects_unknown():
    with pytest.raises(ValueError):
        route(load_config(), "extreme", [])
    with pytest.raises(ValueError):
        route(load_config(), "low", ["billing"])


def test_parsing(tmp_path):
    f = tmp_path / "intake.md"
    f.write_text("DECISION: ACCEPT\nRISK: low\n\n## Scope\nDo X.\n\n## Why\nBecause.\n")
    assert header(f) == {"DECISION": "ACCEPT", "RISK": "low"}
    assert section(f, "Scope") == "Do X."
    assert section(f, "Nope") is None
    assert body_after_header(f).startswith("## Scope")


def test_job_state_round_trip():
    """JobState decodes back with its Stage enum."""
    import asyncio
    from temporalio.converter import DataConverter
    from factory.core.models import JobState, Stage

    async def go():
        conv = DataConverter.default
        payloads = await conv.encode([JobState(7, Stage.NEEDS_HUMAN, "factory-job-7", 1.5)])
        (state,) = await conv.decode(payloads, [JobState])
        assert state.stage is Stage.NEEDS_HUMAN

    asyncio.run(go())


def test_flow_for_labels_first_configured_match_wins():
    from factory.core.config import Flow, flow_for_labels
    from factory.core.models import FlowName
    cfg = load_config().model_copy(update={"flows": {FlowName.CI_DRY_RUN: Flow(label="factory:other"),
                                                     FlowName.IMPLEMENT: Flow(label="factory")}})
    assert flow_for_labels(cfg, ["factory", "factory:other"]) is FlowName.CI_DRY_RUN
    assert flow_for_labels(cfg, ["bug", "factory"]) is FlowName.IMPLEMENT
    assert flow_for_labels(cfg, ["bug"]) is None


def test_configured_flows_are_registered():
    from factory.core.models import FlowName
    from factory.workflows.registry import FLOWS, workflow_id
    assert set(load_config().flows) <= set(FLOWS) == set(FlowName)
    assert workflow_id(FlowName.IMPLEMENT, 7) == "factory-job-7"  # the CLI relies on it


def test_config_rejects_label_on_non_issue_driven_flow():
    from factory.core.config import Flow
    from factory.core.models import FlowName
    from factory.workflows.registry import config_errors
    assert config_errors({FlowName.IMPLEMENT: Flow(label="factory"), FlowName.CI_DRY_RUN: Flow()}) == []
    assert config_errors({FlowName.CI_DRY_RUN: Flow(label="x")}) == [
        "config.json flow 'ci-dry-run' has a label but is not issue-driven"]
    assert config_errors(load_config().flows) == []


@pytest.mark.parametrize("cmd", ["run", "status", "merged"])
def test_cli_rejects_non_issue_driven_flow(cmd):
    import asyncio
    from factory.cli import main
    with pytest.raises(SystemExit, match="not issue-driven"):
        asyncio.run(main([cmd, "5", "--flow", "ci-dry-run"]))


def test_edit_labels_removes_the_flow_label(monkeypatch):
    from factory.activities import issues
    from factory.activities.trackers import github
    from factory.core.config import Flow, TrackerConfig
    from factory.core.models import FlowName, LabelChange
    cfg = load_config().model_copy(update={"flows": {FlowName.IMPLEMENT: Flow(label="factory:impl")},
                                         "tracker": TrackerConfig()})
    calls = []
    monkeypatch.setattr("factory.activities.issues.load_config", lambda: cfg)
    monkeypatch.setattr(github, "gh", lambda *a: calls.append(a))
    issues.edit_labels(LabelChange(5, remove_flow_label=FlowName.IMPLEMENT))
    assert calls == [("issue", "edit", "5", "--remove-label", "factory:impl")]


def test_flows_are_required():
    import pytest
    from pydantic import ValidationError
    data = load_config().model_dump(exclude={"flows"})
    with pytest.raises(ValidationError):
        type(load_config()).model_validate(data)


def test_config_rejects_unknown_flow_name():
    from pydantic import ValidationError
    data = load_config().model_dump()
    data["flows"]["nope"] = {}
    with pytest.raises(ValidationError, match="nope"):
        type(load_config()).model_validate(data)


def test_cli_rejects_unknown_flow_and_lists_valid_names():
    import asyncio
    from factory.cli import main
    with pytest.raises(SystemExit, match="unknown flow 'nope'; flows: implement, ci-dry-run, quick-fix"):
        asyncio.run(main(["run", "5", "--flow", "nope"]))


@pytest.mark.parametrize("flows", [{}, {"ci-dry-run": {}}])  # flow has no entry / no label
def test_edit_labels_skips_a_flow_without_a_label(monkeypatch, flows):
    from factory.activities import issues
    from factory.activities.trackers import github
    from factory.core.models import FlowName, LabelChange, LabelKind
    cfg = type(load_config()).model_validate(load_config().model_dump() | {"flows": flows, "tracker": {}})
    calls = []
    monkeypatch.setattr("factory.activities.issues.load_config", lambda: cfg)
    monkeypatch.setattr(github, "gh", lambda *a: calls.append(a))
    issues.edit_labels(LabelChange(5, remove=[LabelKind.NEEDS_HUMAN], remove_flow_label=FlowName.CI_DRY_RUN))
    assert calls == [("issue", "edit", "5", "--remove-label", cfg.labels.needs_human)]


def test_label_kinds_match_config_labels():
    from factory.core.config import Labels
    from factory.core.models import LabelKind
    assert {k.value for k in LabelKind} == set(Labels.model_fields)


def test_label_payloads_round_trip():
    """Enum fields decode back into enums."""
    import asyncio
    from temporalio.converter import DataConverter
    from factory.core.models import FlowName, LabelChange, LabelKind, QueueIssue

    async def go():
        conv = DataConverter.default
        sent = [LabelChange(5, [LabelKind.NEEDS_INFO], [LabelKind.NEEDS_HUMAN], FlowName.CI_DRY_RUN),
                QueueIssue(5, False, False, "5", FlowName.IMPLEMENT)]
        payloads = await conv.encode(sent)
        assert await conv.decode(payloads, [LabelChange, QueueIssue]) == sent

    asyncio.run(go())


def test_quick_fix_wins_over_implement_and_is_registered():
    from factory.core.config import flow_for_labels
    from factory.core.models import FlowName
    from factory.workflows.registry import FLOWS, workflow_id
    assert flow_for_labels(load_config(), ["factory", "factory:quick-fix"]) is FlowName.QUICK_FIX
    assert FLOWS[FlowName.QUICK_FIX].issue_driven
    assert workflow_id(FlowName.QUICK_FIX, 7) == "factory-quick-fix-7"


def test_agent_roles_have_a_model_and_a_prompt():
    from factory.activities.agents import PROMPTS, TOOLS
    assert all(role in load_config().roles and (PROMPTS / f"{role}.md").exists() for role in TOOLS)


def test_every_quick_fix_reviewer_can_run():
    """Intake is told these reviews are available: each needs a prompt and a routing entry that selects it."""
    from factory.activities.agents import PROMPTS
    from factory.workflows.quick_fix import REVIEWERS
    cfg = load_config()
    surfaces = [s for s in cfg.surface_reviewers if s != "security"]  # security is always handed off
    routed = {lens for risk in cfg.routing for lens in route(cfg, risk, surfaces)}
    assert set(REVIEWERS) <= routed
    assert all((PROMPTS / f"reviewer-{lens}.md").exists() for lens in REVIEWERS)


def test_quick_fix_intake_prompt_names_no_reviews():
    """The available reviews come from `REVIEWERS` in the task message; naming them in the prompt would duplicate it."""
    import re
    from factory.activities.agents import PROMPTS
    cfg = load_config()
    lenses = {lens for table in (cfg.routing, cfg.surface_reviewers) for models in table.values() for lens in models}
    prompt = (PROMPTS / "quick-fix-intake.md").read_text()
    assert [lens for lens in lenses if re.search(rf"\b{lens}`?\s+review", prompt, re.IGNORECASE)] == []


@pytest.mark.parametrize("cmd,stage,ok", [
    ("reject", "needs-info", True), ("reject", "needs-human", True), ("reject", "build", False),
    ("feedback", "needs-human", True), ("feedback", "needs-info", False), ("feedback", "review", False),
])
def test_cli_refuses_feedback_and_reject_outside_their_wait(cmd, stage, ok):
    from factory.cli import refusal
    assert (refusal(cmd, stage) is None) == ok


@pytest.mark.parametrize("cmd,stage,ok", [
    ("merged", "needs-human", True), ("merged", "needs-info", False), ("merged", "build", False),
    ("replied", "needs-info", True), ("replied", "needs-human", False), ("replied", "build", False),
    ("feedback", "needs-human", True), ("reject", "needs-info", True), ("reject", "build", False)])
def test_cli_refusal_covers_every_signal(cmd, stage, ok):
    from factory.cli import refusal
    assert (refusal(cmd, stage) is None) == ok
    if not ok:
        assert f"job is in {stage!r}" in refusal(cmd, stage)


class _Issue:
    def __init__(self, labels):
        self.labels = labels


@pytest.mark.parametrize("labels,flow,both", [
    (["factory"], "implement", False), (["factory:quick-fix"], "quick-fix", False),
    (["factory", "factory:quick-fix"], "quick-fix", True)])
def test_cli_flow_deduces_from_labels(monkeypatch, capsys, labels, flow, both):
    import asyncio
    import json
    from factory.cli import main
    monkeypatch.setattr("factory.cli.get_tracker", lambda cfg: type("T", (), {"get_issue": lambda s, n: _Issue(labels)})())
    asyncio.run(main(["flow", "5"]))
    assert capsys.readouterr().out.strip() == flow
    asyncio.run(main(["flow", "5", "--json"]))
    assert json.loads(capsys.readouterr().out) == {"flow": flow, "labels": labels, "both_set": both}


def test_cli_flow_without_a_label_exits_3(monkeypatch, capsys):
    import asyncio
    from factory.cli import main
    monkeypatch.setattr("factory.cli.get_tracker", lambda cfg: type("T", (), {"get_issue": lambda s, n: _Issue(["bug"])})())
    with pytest.raises(SystemExit) as e:
        asyncio.run(main(["flow", "5"]))
    assert e.value.code == 3
    assert "factory:quick-fix" in capsys.readouterr().err


def test_cli_runs_maps_status_and_missing(monkeypatch):
    import asyncio
    from temporalio.client import WorkflowExecutionStatus as S
    from temporalio.service import RPCError, RPCStatusCode
    from factory.cli import run_statuses

    class Handle:
        def __init__(self, wf_id):
            self.id = wf_id

        async def describe(self):
            if "quick-fix" in self.id:
                raise RPCError("not found", RPCStatusCode.NOT_FOUND, b"")
            return type("D", (), {"status": S.TERMINATED})()

    client = type("C", (), {"get_workflow_handle": lambda s, i: Handle(i)})()
    out = asyncio.run(run_statuses(client, load_config(), 7))
    assert out == [{"flow": "implement", "workflow_id": "factory-job-BAR-7", "status": "TERMINATED"},
                   {"flow": "quick-fix", "workflow_id": "factory-quick-fix-BAR-7", "status": "NONE"}]


def test_cli_missing_job_exits_3(monkeypatch, capsys):
    import asyncio
    from temporalio.service import RPCError, RPCStatusCode
    from factory.cli import main

    class Handle:
        async def query(self, *a):
            raise RPCError("not found", RPCStatusCode.NOT_FOUND, b"")

    async def connect(*a, **kw):
        return type("C", (), {"get_workflow_handle": lambda s, i: Handle()})()

    monkeypatch.setattr("factory.cli.Client.connect", connect)
    with pytest.raises(SystemExit) as e:
        asyncio.run(main(["merged", "5"]))
    assert e.value.code == 3
    assert "no implement job for 5" in capsys.readouterr().err
