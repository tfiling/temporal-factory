"""Mocked activities and the runner shared by the issue-driven flow tests."""

import asyncio
import uuid
from dataclasses import replace

from temporalio import activity
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from factory.core.models import (AGENTS_QUEUE, GIT_QUEUE, ORCHESTRATION_QUEUE, AgentRequest, AgentResult, Comment, BuildResult, DecisionResult, FlowName, GateResult,
                            IntakeResult, Job, LabelChange, MergeResult, PrInfo, ReviewResult, SetupArgs,
                            TextArgs)
from factory.workflows.implement import ImplementWorkflow

JOB = Job("001-x", 1, "x", "/d", "/r", "/w", "factory/001-x", "main", FlowName.IMPLEMENT, max_rounds=3)
CALLS: list[str] = []
LABEL_CHANGES: list = []
COMMENTS: list[str] = []  # comment_issue bodies
REQUESTS: list[AgentRequest] = []  # builder and reviewer requests
SETUPS: list[SetupArgs] = []
DISCARDS: list[TextArgs] = []
REJECT = ("reject", "no thanks")


def make_activities(decision=("ACCEPT",), build="READY", gates=("PASS",), reviews=(("PASS",),),
                    approvals=("APPROVE",), merges=(True,), surfaces=(),
                    routed=None):
    """gates: verdict per round; reviews: verdicts per round (one per lens, in order code, ux);
    approvals: approver decision per call; merges: sync_and_merge outcome per call."""
    CALLS.clear()
    LABEL_CHANGES.clear()
    COMMENTS.clear()
    REQUESTS.clear()
    SETUPS.clear()
    DISCARDS.clear()
    routed = routed or {"code": "haiku", "ux": "sonnet"}
    decisions, gates, approvals, merges = list(decision), list(gates), list(approvals), list(merges)

    def rec(name, value):
        @activity.defn(name=name)
        async def fn(_arg=None):
            CALLS.append(name)
            return value() if callable(value) else value
        return fn

    lenses = list(routed)

    @activity.defn(name="comment_issue")
    async def comment_issue(c: Comment) -> None:
        CALLS.append("comment_issue")
        COMMENTS.append(c.body)

    @activity.defn(name="setup_job")
    async def setup_job(args: SetupArgs) -> Job:
        CALLS.append("setup_job")
        SETUPS.append(args)
        return replace(JOB, flow=args.flow)

    @activity.defn(name="run_intake")
    async def run_intake(req: AgentRequest) -> IntakeResult:
        CALLS.append("run_intake")
        REQUESTS.append(req)
        d = decisions.pop(0) if len(decisions) > 1 else decisions[0]
        return IntakeResult(d, "low", list(surfaces), False, "body", AgentResult(cost_usd=1.0))

    @activity.defn(name="run_builder")
    async def run_builder(req: AgentRequest) -> BuildResult:
        CALLS.append("run_builder")
        REQUESTS.append(req)
        return BuildResult(build, "stuck" if build == "BLOCKED" else "", AgentResult("s1", 2.0))

    @activity.defn(name="discard_build")
    async def discard_build(a: TextArgs) -> str:
        CALLS.append("discard_build")
        DISCARDS.append(a)
        return "quick-fix-build"

    @activity.defn(name="edit_labels")
    async def edit_labels(change: LabelChange) -> None:
        CALLS.append("edit_labels")
        LABEL_CHANGES.append(change)

    @activity.defn(name="run_reviewer")
    async def run_reviewer(req: AgentRequest) -> ReviewResult:
        CALLS.append("run_reviewer")
        REQUESTS.append(req)
        verdicts = reviews[min(req.round, len(reviews)) - 1]
        lens = req.role.removeprefix("reviewer-")
        return ReviewResult(lens, verdicts[lenses.index(lens) % len(verdicts)], 0.5)

    return [
        setup_job, run_intake, rec("route_job", routed),
        comment_issue, edit_labels, rec("create_worktree", None),
        rec("run_spec_writer", AgentResult(cost_usd=1.0)),
        run_builder, rec("verify_build", ""), rec("run_gate", lambda: GateResult(gates.pop(0), "abc", 0, [])),
        rec("ensure_pr", PrInfo(7, "https://github.com/o/r/pull/7")), run_reviewer,
        rec("run_approver", lambda: DecisionResult(approvals.pop(0), "needs a look", AgentResult(cost_usd=1.0))),
        rec("sync_and_merge", lambda: MergeResult(merges.pop(0), "" if merges and merges[0] else "conflict")),
        rec("cleanup_worktree", None), rec("escalate_job", None), rec("write_feedback", 1),
        rec("reject_job", None), rec("restart_intake", None), discard_build,
    ]


async def run_job(signals=(), flow=ImplementWorkflow, **kw):
    """Runs a job; each (signal, arg) is sent after the job's next escalation, in order."""
    async with await WorkflowEnvironment.start_time_skipping() as env:
        acts = make_activities(**kw)
        async with (Worker(env.client, task_queue=ORCHESTRATION_QUEUE, workflows=[flow], activities=acts),
                    Worker(env.client, task_queue=AGENTS_QUEUE, activities=acts),
                    Worker(env.client, task_queue=GIT_QUEUE, activities=acts)):
            handle = await env.client.start_workflow(
                flow.run, 1, id=f"t-{uuid.uuid4()}", task_queue=ORCHESTRATION_QUEUE)
            for i, (name, *arg) in enumerate(signals, start=1):
                while (await handle.query(flow.status))["waits"] < i:
                    await asyncio.sleep(0.05)
                await handle.signal(name, *arg)
            return await handle.result(), await handle.query(flow.status)
