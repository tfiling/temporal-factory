"""ImplementWorkflow: one issue (GitHub or Linear) → merged PR.

intake → route → spec → [build → gate → review]* → approve → merge, with escalation to a human
(signals: human_feedback, reject, pr_merged). Ported from the v2 state machine in factory/bin/job.
Keep features/temporal_factory/Workflows/Implement.md in sync with any change here.
"""

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from factory.activities.issues import setup_job
    from factory.core.models import FlowName, SetupArgs, Stage

from factory.workflows.base import FactoryWorkflow
from factory.workflows.options import GIT
from factory.workflows.steps.build import build_rounds
from factory.workflows.steps.intake import intake, reject_at_intake
from factory.workflows.steps.prepare import prepare


@workflow.defn
class ImplementWorkflow(FactoryWorkflow):
    flow = FlowName.IMPLEMENT

    @workflow.run
    async def run(self, issue: int) -> Stage:
        self.issue = issue
        return await self.reporting(self._run(issue))

    async def _run(self, issue: int) -> Stage:
        job = await workflow.execute_activity(setup_job, SetupArgs(issue, self.flow), **GIT)
        self.job_dir = job.dir
        result = await intake(self, job)
        if result is None:  # rejected while waiting for the author
            return await self.finish(job, Stage.REJECTED)
        if result.decision == "REJECT":
            return await reject_at_intake(self, job, result)
        reviewers = await prepare(self, job, result)
        return await build_rounds(self, job, reviewers)
