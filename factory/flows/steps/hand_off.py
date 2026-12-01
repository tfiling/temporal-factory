"""Hand an issue to another flow: at intake, or after a build that couldn't finish (the build is discarded)."""

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from factory.activities.issues import comment_issue, edit_labels, restart_intake
    from factory.activities.merge import discard_build
    from factory.core.models import Comment, FlowName, LabelChange, Stage, TextArgs

from factory.flows.options import GIT


async def hand_off(wf, job, to: FlowName, body: str) -> Stage:
    """Comment `body` under a hand-off heading, archive intake.md for the next flow's intake, then swap the flow
    labels. The labels go last: until they change, the queue can't start `to`, and a failure before that leaves
    the issue with this flow."""
    heading = f"### Factory {wf.flow.value}: handed to `{to.value}`"
    await workflow.execute_activity(comment_issue, Comment(job.issue, f"{heading}\n\n{body}"), **GIT)
    await workflow.execute_activity(restart_intake, job, **GIT)
    await workflow.execute_activity(
        edit_labels, LabelChange(job.issue, remove_flow_label=wf.flow, add_flow_label=to), **GIT)
    wf.stage = Stage.HANDED_OFF
    return wf.stage


async def hand_off_build(wf, job, to: FlowName, why: str) -> Stage:
    """The build couldn't finish (`why`): close the PR, delete the branch and worktree, move the build artifacts
    aside, and hand the issue to `to`, which starts over from the base branch."""
    closed = f" and PR #{wf.pr_number} is closed" if wf.pr_number else ""
    await workflow.execute_activity(
        discard_build, TextArgs(job, f"Closed: {job.issue_ref} moved to the `{to.value}` flow, which starts over.",
                                wf.pr_number), **GIT)
    wf.pr_number = wf.pr_url = None
    body = (f"The {wf.flow.value} flow stopped in round {wf.round}.\n\n{why}\n\n"
            f"The issue moves to the `{to.value}` flow, which starts over from `{job.base}`. "
            f"The {wf.flow.value} branch is deleted{closed}.")
    return await hand_off(wf, job, to, body)
