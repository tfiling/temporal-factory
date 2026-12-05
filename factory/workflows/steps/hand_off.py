"""Move an issue to another flow: hand it off (at intake, or after a build that couldn't finish), plus the
helpers the quick-fix rejection (`reject.py`) shares: discard the build, and move the issue to the next flow."""

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from factory.activities.issues import comment_issue, edit_labels, restart_intake
    from factory.activities.merge import discard_build
    from factory.core.models import Comment, FlowName, LabelChange, LabelKind, Stage, TextArgs

from factory.workflows.options import GIT


async def discard(wf, job, close_text: str) -> str:
    """Close the PR (with `close_text`), delete the branch and worktree, and move the build artifacts aside.
    Returns " and PR #N is closed" for the issue comment, or ""."""
    closed = f" and PR #{wf.pr_number} is closed" if wf.pr_number else ""
    await workflow.execute_activity(discard_build, TextArgs(job, close_text, wf.pr_number), **GIT)
    wf.pr_number = wf.pr_url = None
    return closed


async def move_to_flow(wf, job, to: FlowName) -> None:
    """Archive intake.md for the next flow's intake, then leave `to`'s label as the only factory label. The
    labels go last: until they change, the queue can't start `to`, and a failure before that leaves the issue
    with this flow."""
    await workflow.execute_activity(restart_intake, job, **GIT)
    await workflow.execute_activity(edit_labels, LabelChange(
        job.issue, remove=[LabelKind.NEEDS_HUMAN, LabelKind.NEEDS_INFO], remove_flow_label=wf.flow,
        add_flow_label=to), **GIT)


async def hand_off(wf, job, to: FlowName, body: str) -> Stage:
    """Comment `body` under a hand-off heading and move the issue to `to`."""
    heading = f"### Factory {wf.flow.value}: handed to `{to.value}`"
    await workflow.execute_activity(comment_issue, Comment(job.issue, f"{heading}\n\n{body}"), **GIT)
    await move_to_flow(wf, job, to)
    wf.stage = Stage.HANDED_OFF
    return wf.stage


async def hand_off_build(wf, job, to: FlowName, why: str) -> Stage:
    """The build couldn't finish (`why`): discard it and hand the issue to `to`, which starts over from base."""
    closed = await discard(wf, job, f"Closed: {job.issue_ref} moved to the `{to.value}` flow, which starts over.")
    body = (f"The {wf.flow.value} flow stopped in round {wf.round}.\n\n{why}\n\n"
            f"The issue moves to the `{to.value}` flow, which starts over from `{job.base}`. "
            f"The {wf.flow.value} branch is deleted{closed}.")
    return await hand_off(wf, job, to, body)
