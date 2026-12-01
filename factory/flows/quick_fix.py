"""QuickFixWorkflow: a small, fully described issue → merged PR, without a spec.

intake → (hand off to implement | route → [build → gate → review]* → approve → merge). Escalates like implement.
Keep features/temporal_factory/Flows/Quick-fix.md in sync with any change here.
"""

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from factory.activities.issues import setup_job
    from factory.core.models import FlowName, SetupArgs, Stage

from factory.flows.base import FactoryWorkflow
from factory.flows.options import GIT
from factory.flows.steps.build import build_rounds
from factory.flows.steps.intake import hand_off, intake
from factory.flows.steps.prepare import prepare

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
            return await hand_off(self, job, result, FlowName.IMPLEMENT)
        if "security" in result.surfaces:  # PRD R6: never a quick fix; the prompt forbids this ACCEPT
            return await hand_off(self, job, result, FlowName.IMPLEMENT, note=SECURITY_NOTE)
        reviewers = await prepare(self, job, result, write_spec=False, lenses=REVIEWERS)
        return await build_rounds(self, job, reviewers, message="Fix the issue.", builder="quick-fix-builder")
