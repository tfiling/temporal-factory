"""QuickFixWorkflow with mocked activities in a time-skipping Temporal test server."""

import pytest

from factory.core.models import FlowName, LabelChange, SetupArgs, Stage
from factory.flows.quick_fix import REVIEWERS, QuickFixWorkflow
from flow_fakes import CALLS, COMMENTS, LABEL_CHANGES, REJECT, REQUESTS, SETUPS, run_job

# what routing returns for a medium-risk change with a ui surface, plus security
ROUTED = {"code": "sonnet", "ux": "sonnet", "ui": "haiku", "security": "opus"}


def roles():
    return [r.role for r in REQUESTS]


@pytest.mark.parametrize("routed,reviewers", [
    ({"code": "haiku"}, ["reviewer-code"]),
    ({"code": "haiku", "ux": "sonnet", "ui": "haiku"}, ["reviewer-code", "reviewer-ui"])])
async def test_happy_path_has_no_spec_and_a_reviewer_subset(routed, reviewers):
    stage, status = await run_job(flow=QuickFixWorkflow, routed=routed)
    assert stage == Stage.MERGED and status["round"] == 1 and status["waits"] == 0
    assert SETUPS == [SetupArgs(1, FlowName.QUICK_FIX)]
    assert "run_spec_writer" not in CALLS and "create_worktree" in CALLS
    assert roles() == ["quick-fix-intake", "quick-fix-builder", *reviewers]
    assert f"Reviews available to a quick fix: {', '.join(REVIEWERS)}." in REQUESTS[0].message


@pytest.mark.parametrize("decision,surfaces,note", [
    ("HANDOFF", (), False), ("HANDOFF", ("security",), False), ("ACCEPT", ("security",), True)])
async def test_hands_off_to_implement(decision, surfaces, note):
    stage, _ = await run_job(flow=QuickFixWorkflow, decision=(decision,), surfaces=surfaces, routed=ROUTED)
    assert stage == Stage.HANDED_OFF
    assert LABEL_CHANGES == [LabelChange(1, remove_flow_label=FlowName.QUICK_FIX,
                                         add_flow_label=FlowName.IMPLEMENT)]
    assert CALLS == ["setup_job", "run_intake", "comment_issue", "edit_labels", "restart_intake"]
    assert COMMENTS[0].startswith("### Factory quick-fix: handed to `implement`")
    assert ("security surface" in COMMENTS[0]) == note  # says why when the flow overrode an ACCEPT


async def test_gate_fails_every_round_escalates_after_max_rounds():
    stage, status = await run_job(flow=QuickFixWorkflow, gates=("FAIL",) * 3, signals=[REJECT])
    assert stage == Stage.REJECTED and status["waits"] == 1
    assert CALLS.count("run_builder") == 3 and "run_reviewer" not in CALLS


async def test_blocked_builder_escalates_then_reject():
    stage, _ = await run_job(flow=QuickFixWorkflow, build="BLOCKED", signals=[REJECT])
    assert stage == Stage.REJECTED and "reject_job" in CALLS and "run_gate" not in CALLS
