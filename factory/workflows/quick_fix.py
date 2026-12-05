"""QuickFixWorkflow: a small, fully described issue → merged PR, without a spec.

intake → (hand off to implement | route → [build → gate → review]* → approve → merge). A blocked builder or
exhausted rounds discard the build, hand the issue to implement and fail this workflow; other trouble escalates
to a human, as in implement. A human's reject there also discards the build and moves the issue to implement.
Keep features/temporal_factory/Workflows/Quick-fix.md in sync with any change here.
"""

from temporalio import workflow
from temporalio.exceptions import ApplicationError

with workflow.unsafe.imports_passed_through():
    from factory.activities.issues import setup_job
    from factory.core.models import FlowName, SetupArgs, Stage

from factory.workflows.base import FactoryWorkflow
from factory.workflows.options import GIT
from factory.workflows.steps.build import build_rounds
from factory.workflows.steps.hand_off import hand_off
from factory.workflows.steps.intake import intake
from factory.workflows.steps.prepare import prepare

REVIEWERS = ("code", "ui")
SECURITY_NOTE = "Intake accepted a change with a security surface. Those are never quick fixes."


@workflow.defn
class QuickFixWorkflow(FactoryWorkflow):
    flow = FlowName.QUICK_FIX

    @workflow.run
    async def run(self, issue: int) -> Stage:
        self.issue = issue
        return await self.reporting(self._run(issue))

    async def _run(self, issue: int) -> Stage:
        job = await workflow.execute_activity(setup_job, SetupArgs(issue, self.flow), **GIT)
        self.job_dir = job.dir
        # This intake never answers NEEDS-INFO, so it always returns a result.
        result = await intake(self, job, role="quick-fix-intake",
                              message="Decide whether this is a quick fix and write intake.md. "
                                      f"Reviews available to a quick fix: {', '.join(REVIEWERS)}.")
        if result.decision == "HANDOFF":
            return await hand_off(self, job, FlowName.IMPLEMENT, result.body)
        if "security" in result.surfaces:  # PRD R6: never a quick fix; the prompt forbids this ACCEPT
            return await hand_off(self, job, FlowName.IMPLEMENT, f"{SECURITY_NOTE}\n\n{result.body}")
        reviewers = await prepare(self, job, result, write_spec=False, lenses=REVIEWERS)
        stage = await build_rounds(self, job, reviewers, message="Fix the issue.", builder="quick-fix-builder",
                                   hand_off_to=FlowName.IMPLEMENT, reject_to=FlowName.IMPLEMENT)
        # Both move the issue to implement; fail, so it shows as a failed quick fix and the job id can be reused.
        if stage is Stage.HANDED_OFF:  # the fix wasn't quick after all
            raise ApplicationError(f"handed to implement in round {self.round}: the quick fix couldn't finish "
                                   f"(see the issue comment)", type="QuickFixTooComplex", non_retryable=True)
        if stage is Stage.REJECTED:  # a human decided it isn't a quick fix
            raise ApplicationError(f"rejected by a human in round {self.round} and moved to implement "
                                   f"(see the issue comment)", type="QuickFixRejected", non_retryable=True)
        return stage
