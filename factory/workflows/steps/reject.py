"""A human rejected the job as this flow, not the issue: discard the build and move the issue to another flow."""

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from factory.activities.issues import comment_issue
    from factory.core.models import Comment, FlowName, Stage

from factory.workflows.options import GIT
from factory.workflows.steps.hand_off import discard, move_to_flow


async def reject_to_flow(wf, job, to: FlowName, reason: str) -> Stage:
    """Close the PR, delete the branch and worktree, archive the build and intake, comment the human's reason,
    and leave `to`'s label on the issue. No rejection.md: `to` starts from a clean job folder."""
    flow = wf.flow.value
    closed = await discard(wf, job, f"Closed: a human rejected {job.issue_ref} as a {flow}; "
                                    f"it moves to the `{to.value}` flow.")
    quoted = "\n".join(f"> {line}" for line in reason.strip().splitlines()) or "> (no reason given)"
    body = (f"### Factory {flow}: rejected, moved to `{to.value}`\n\n{quoted}\n\n"
            f"A human decided this needs the full `{to.value}` flow. It starts over from `{job.base}`. "
            f"The {flow} branch is deleted{closed}.")
    await workflow.execute_activity(comment_issue, Comment(job.issue, body), **GIT)
    await move_to_flow(wf, job, to)
    wf.stage = Stage.REJECTED
    return wf.stage
