"""Author replies (`author_replied` sent straight to the child, as `cli replied` does): the queue counts the job
as working again, and a duplicate reply doesn't answer the next question."""

import asyncio

from temporalio import activity
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from factory.core.models import (AGENTS_QUEUE, GIT_QUEUE, ORCHESTRATION_QUEUE, AgentRequest, AgentResult, FlowName,
                                 BuildResult, DecisionResult, GateResult, IntakeResult, Job, MergeResult, PrInfo,
                                 QueueInput, QueueIssue, QueueSnapshot, ReviewResult, SetupArgs)
from factory.workflows.base import FactoryWorkflow
from factory.workflows.implement import ImplementWorkflow
from factory.workflows.queue import FactoryQueueWorkflow


def make_activities(st):
    def rec(name, value):
        @activity.defn(name=name)
        async def fn(_arg=None):
            return value
        return fn

    @activity.defn(name="list_queue_issues")
    async def list_queue_issues() -> QueueSnapshot:
        # needs_info/replied stay False: the queue never relays a reply itself, only the "CLI" does
        return QueueSnapshot([QueueIssue(n, False, False, str(n), FlowName.IMPLEMENT) for n in st["issues"]], 1)

    @activity.defn(name="setup_job")
    async def setup_job(args: SetupArgs) -> Job:
        issue = args.issue
        return Job(f"{issue:03d}-x", issue, "x", "/d", "/r", "/w", f"factory/{issue}", "main", args.flow)

    @activity.defn(name="run_intake")
    async def run_intake(req: AgentRequest) -> IntakeResult:
        n = req.job.issue
        st["intakes"][n] = st["intakes"].get(n, 0) + 1
        decision = "NEEDS-INFO" if n in st["ask"] and st["intakes"][n] <= st["ask"][n] else "ACCEPT"
        return IntakeResult(decision, "low", [], False, "body", AgentResult())

    @activity.defn(name="restart_intake")
    async def restart_intake(_job: Job) -> None:
        st["restarts"] += 1

    @activity.defn(name="run_builder")
    async def run_builder(req: AgentRequest) -> BuildResult:
        st["building"].add(req.job.issue)
        st["max"] = max(st["max"], len(st["building"]))
        await st["release"].wait()
        st["building"].discard(req.job.issue)
        return BuildResult("READY", "", AgentResult("s", 1.0))

    return [
        list_queue_issues, setup_job, run_intake, restart_intake, run_builder,
        rec("cleanup_worktree", None), rec("route_job", {"code": "haiku"}), rec("comment_issue", None),
        rec("edit_labels", None), rec("create_worktree", None), rec("run_spec_writer", AgentResult()),
        rec("verify_build", ""), rec("run_gate", GateResult("PASS", "abc", 0, [])),
        rec("ensure_pr", PrInfo(7, "https://x/pull/7")), rec("run_reviewer", ReviewResult("code", "PASS", 0.0)),
        rec("run_approver", DecisionResult("APPROVE", "", AgentResult())), rec("sync_and_merge", MergeResult(True)),
    ]


async def until(pred, tries=100):
    for _ in range(tries):
        if await pred():
            return True
        await asyncio.sleep(0.1)
    return False


async def test_cli_reply_makes_the_queue_count_the_job_as_working():
    st = {"issues": [1], "ask": {1: 1}, "intakes": {}, "restarts": 0, "building": set(), "max": 0,
          "release": asyncio.Event()}
    acts = make_activities(st)
    async with await WorkflowEnvironment.start_local() as env:
        async with (Worker(env.client, task_queue=ORCHESTRATION_QUEUE,
                           workflows=[ImplementWorkflow, FactoryQueueWorkflow], activities=acts),
                    Worker(env.client, task_queue=AGENTS_QUEUE, activities=acts),
                    Worker(env.client, task_queue=GIT_QUEUE, activities=acts)):
            queue = await env.client.start_workflow(FactoryQueueWorkflow.run, QueueInput(poll_seconds=0.1), id="q",
                                                    task_queue=ORCHESTRATION_QUEUE)
            status = lambda: queue.query(FactoryQueueWorkflow.status)  # noqa: E731

            async def job1_waiting():
                return (await status())["jobs"].get("factory-job-1", {}).get("stage") == "needs-info"
            assert await until(job1_waiting)

            # `factory.cli replied 1`
            await env.client.get_workflow_handle("factory-job-1").signal(FactoryWorkflow.author_replied)

            async def job1_building():
                return 1 in st["building"]
            assert await until(job1_building)
            await asyncio.sleep(0.5)  # several queue polls
            s1 = await status()

            st["issues"] = [1, 2]  # a new issue arrives; cap is 1 and #1 is working

            async def job2_building():
                return 2 in st["building"]
            started_2 = await until(job2_building, tries=20)
            s2 = await status()
            st["release"].set()
            await queue.terminate()

    assert st["restarts"] == 1
    assert s1["jobs"]["factory-job-1"]["stage"] != "needs-info", s1
    assert s1["working"] == 1, s1
    assert not started_2 and st["max"] == 1, (s2, st["max"])


async def test_a_duplicate_reply_does_not_answer_the_next_question():
    """The queue relays the reply, then the operator also runs `cli replied` (or the queue relays twice)."""
    st = {"issues": [], "ask": {1: 2}, "intakes": {}, "restarts": 0, "building": set(), "max": 0,
          "release": asyncio.Event()}
    acts = [a for a in make_activities(st) if activity._Definition.from_callable(a).name != "restart_intake"]
    gate, started = asyncio.Event(), asyncio.Event()

    @activity.defn(name="restart_intake")
    async def slow_restart(_job: Job) -> None:
        st["restarts"] += 1
        started.set()
        await gate.wait()
    acts.append(slow_restart)
    st["release"].set()
    async with await WorkflowEnvironment.start_local() as env:
        async with (Worker(env.client, task_queue=ORCHESTRATION_QUEUE, workflows=[ImplementWorkflow], activities=acts),
                    Worker(env.client, task_queue=AGENTS_QUEUE, activities=acts),
                    Worker(env.client, task_queue=GIT_QUEUE, activities=acts)):
            h = await env.client.start_workflow(ImplementWorkflow.run, 1, id="factory-job-1",
                                                task_queue=ORCHESTRATION_QUEUE)

            async def waiting():
                return (await h.query(FactoryWorkflow.status))["stage"] == "needs-info"
            assert await until(waiting)
            await h.signal(FactoryWorkflow.author_replied)  # the real reply
            await started.wait()
            await h.signal(FactoryWorkflow.author_replied)  # duplicate, while restart_intake runs
            gate.set()
            await asyncio.sleep(1.0)  # intake round 2 says NEEDS-INFO again
            s = await h.query(FactoryWorkflow.status)
            await h.terminate()
    assert s["stage"] == "needs-info", s  # round 2 waits for a new reply
    assert st["restarts"] == 1 and st["intakes"][1] == 2, (st["restarts"], st["intakes"])
