"""QuickFixWorkflow with mocked activities in a time-skipping Temporal test server."""

import pytest
from temporalio.client import WorkflowFailureError

from factory.core.models import FlowName, LabelChange, LabelKind, SetupArgs, Stage
from factory.workflows.quick_fix import REVIEWERS, QuickFixWorkflow
from flow_fakes import CALLS, COMMENTS, DISCARDS, LABEL_CHANGES, REJECT, REQUESTS, SETUPS, run_job

SWAP = [LabelChange(1, remove=[LabelKind.NEEDS_HUMAN, LabelKind.NEEDS_INFO], remove_flow_label=FlowName.QUICK_FIX,
                    add_flow_label=FlowName.IMPLEMENT)]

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
    assert LABEL_CHANGES == SWAP
    assert CALLS == ["setup_job", "run_intake", "comment_issue", "restart_intake", "edit_labels"]
    assert COMMENTS[0].startswith("### Factory quick-fix: handed to `implement`")
    assert ("security surface" in COMMENTS[0]) == note  # says why when the flow overrode an ACCEPT


async def handed_off_mid_build(**kw):
    """Runs a quick fix that must hand off mid-build; returns the workflow's failure."""
    with pytest.raises(WorkflowFailureError) as err:
        await run_job(flow=QuickFixWorkflow, **kw)
    assert err.value.cause.type == "QuickFixTooComplex"
    assert LABEL_CHANGES == SWAP and "escalate_job" not in CALLS  # no human involved
    # discard the build first, swap the labels last: the queue can't start implement on a half-cleaned job
    assert CALLS[-4:] == ["discard_build", "comment_issue", "restart_intake", "edit_labels"]
    assert COMMENTS[-1].startswith("### Factory quick-fix: handed to `implement`")
    assert "moves to the `implement` flow, which starts over from `main`" in COMMENTS[-1]
    return err.value


async def test_blocked_builder_hands_off_mid_build():
    await handed_off_mid_build(build="BLOCKED")
    assert "The builder is blocked:\n\nstuck" in COMMENTS[-1] and "run_gate" not in CALLS
    assert DISCARDS[0].pr is None and "PR #" not in COMMENTS[-1]


async def test_gate_failing_every_round_hands_off_mid_build():
    await handed_off_mid_build(gates=("FAIL",) * 3)
    assert CALLS.count("run_builder") == 3 and "run_reviewer" not in CALLS
    assert "stopped in round 3" in COMMENTS[-1] and "The gate failed in round 3" in COMMENTS[-1]


async def test_review_changes_every_round_hands_off_and_closes_the_pr():
    await handed_off_mid_build(gates=("PASS",) * 3, reviews=(("CHANGES",),) * 3)
    assert CALLS.count("run_reviewer") == 3 and "run_approver" not in CALLS
    assert DISCARDS[0].pr == 7 and "PR #7 is closed" in COMMENTS[-1]


async def test_approver_escalation_waits_for_a_human_and_a_reject_moves_it_to_implement():
    with pytest.raises(WorkflowFailureError) as err:
        await run_job(flow=QuickFixWorkflow, approvals=("ESCALATE",), signals=[REJECT])
    assert err.value.cause.type == "QuickFixRejected"
    assert "escalate_job" in CALLS and "reject_job" not in CALLS and LABEL_CHANGES == SWAP
    # clean up first, swap the labels last
    assert CALLS[-4:] == ["discard_build", "comment_issue", "restart_intake", "edit_labels"]
    assert DISCARDS[0].pr == 7
    assert COMMENTS[-1].startswith("### Factory quick-fix: rejected, moved to `implement`")
    assert "> no thanks" in COMMENTS[-1] and "PR #7 is closed" in COMMENTS[-1]


async def test_checks_timeout_escalates_without_hand_off():
    """A timeout waits for a human (escalate_job), unlike BLOCKED, which hands off at once."""
    with pytest.raises(WorkflowFailureError) as err:
        await run_job(flow=QuickFixWorkflow, build="TIMEOUT", signals=[REJECT])
    assert err.value.cause.type == "QuickFixRejected"
    assert "escalate_job" in CALLS and "run_gate" not in CALLS and CALLS.count("run_builder") == 1
