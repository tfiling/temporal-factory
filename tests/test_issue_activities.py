"""Issue activities and tracker-check with a fake tracker."""

import asyncio

import pytest
from temporalio.exceptions import ApplicationError
from temporalio.testing import ActivityEnvironment

from factory.activities import agents, github, human, issues
from factory.activities.trackers.github import GitHubTracker
from factory.cli import main
from factory.core.config import TrackerConfig, load_config
from factory.core.issues import IssueComment, TrackerIssue
from factory.core.models import (AgentRequest, AgentResult, FlowName, Job, LabelChange, QueueIssue, SetupArgs,
                                 TextArgs)

LINEAR = load_config().model_copy(update={"tracker": TrackerConfig(kind="linear", team="BAR")})
LABELS = ["factory", "factory:needs-info", "factory:needs-human", "factory:quick-fix"]
SETUP = SetupArgs(5, FlowName.IMPLEMENT)


def found(number=5, open=True, labels=("factory",)):
    comments = [IssueComment("op", "op", "### Factory intake: NEEDS-INFO", "1", True),
                IssueComment("ann", "ann", "yes", "2")]
    return TrackerIssue(number, f"BAR-{number}", "Do X", "body", "https://x", "ann", "ann", open,
                        list(labels), comments)


class FakeTracker:
    source = "Linear"

    def __init__(self, issue=None, missing=()):
        self.issue, self.missing = issue or found(), set(missing)

    def describe(self):
        return "linear, team BAR (Barav)"

    def get_issue(self, number):
        return self.issue

    def list_open(self, labels):
        return [self.issue]

    def label_status(self, names):
        return {n: None if n in self.missing else "team" for n in names}

    def current_user(self):
        return "op", "galtfilin"

    def job_id(self, number, title):
        return f"bar-{number}-do-x"

    def pr_link_line(self, number):
        return f"Fixes BAR-{number}"


@pytest.fixture
def fake(monkeypatch, tmp_path):
    def use(tracker):
        monkeypatch.setattr(issues, "load_config", lambda: LINEAR)
        monkeypatch.setattr(issues, "get_tracker", lambda cfg: tracker)
        monkeypatch.setattr(issues, "ensure_repo", lambda: tmp_path / "repo")
        monkeypatch.setenv("FACTORY_DATA", str(tmp_path))
        return tracker

    return use


def test_setup_job_builds_the_linear_job(fake, tmp_path):
    fake(FakeTracker())
    job = ActivityEnvironment().run(issues.setup_job, SETUP)
    assert (job.id, job.issue_ref, job.branch) == ("bar-5-do-x", "BAR-5", "factory/bar-5-do-x")
    assert (tmp_path / "jobs" / job.id / "issue.md").read_text().startswith("# Issue BAR-5: Do X")


@pytest.mark.parametrize("tracker,message", [
    (FakeTracker(missing=["factory:needs-human"]),
     "Linear labels missing in team BAR or the workspace: factory:needs-human; create them"),
    (FakeTracker(found(open=False)), "issue BAR-5 is not open with the `factory` label"),
    (FakeTracker(found(labels=[])), "issue BAR-5 is not open with the `factory` label")])
def test_setup_job_fails_without_retry(fake, tracker, message):
    fake(tracker)
    with pytest.raises(ApplicationError) as err:
        ActivityEnvironment().run(issues.setup_job, SETUP)
    assert err.value.message == message and err.value.non_retryable


def test_list_queue_issues_sets_the_key(fake):
    fake(FakeTracker())
    expected = [QueueIssue(5, False, True, "BAR-5", FlowName.IMPLEMENT)]
    assert ActivityEnvironment().run(issues.list_queue_issues).issues == expected


@pytest.mark.parametrize("tracker,line", [(FakeTracker(), "Fixes BAR-5"), (GitHubTracker(), "Closes #5")])
def test_ensure_pr_body_links_the_issue(monkeypatch, tmp_path, tracker, line):
    (tmp_path / "spec.md").write_text("# T\n\n## Summary\n- s\n")
    created = []

    def gh_json(*args):
        return [{"number": 1, "url": "u"}] if created else []

    monkeypatch.setattr(github, "gh_json", gh_json)
    monkeypatch.setattr(github, "gh", lambda *a: created.append(a))
    monkeypatch.setattr(github, "get_tracker", lambda cfg: tracker)
    job = Job("j", 5, "T", str(tmp_path), "/r", "/w", "factory/j", "main", FlowName.IMPLEMENT)
    ActivityEnvironment().run(github.ensure_pr, job)
    assert created[0][-1] == f"{line}\n\n- s"


@pytest.mark.parametrize("missing", [(), ("factory:needs-human",)])
def test_cli_tracker_check(monkeypatch, capsys, missing):
    monkeypatch.setattr("factory.cli.get_tracker", lambda cfg: FakeTracker(missing=missing))
    if missing:
        with pytest.raises(SystemExit) as err:
            asyncio.run(main(["tracker-check"]))
        assert err.value.code == 1
    else:
        asyncio.run(main(["tracker-check"]))
    assert capsys.readouterr().out.splitlines() == [
        "tracker: linear, team BAR (Barav)", "operator: galtfilin",
        *(f"label {n}: {'MISSING' if n in missing else 'ok (team)'}" for n in LABELS)]


def test_cli_tracker_check_prints_the_reason(monkeypatch):
    def broken(cfg):
        raise ApplicationError("unknown Linear team BAR")

    monkeypatch.setattr("factory.cli.get_tracker", broken)
    with pytest.raises(SystemExit, match="unknown Linear team BAR"):
        asyncio.run(main(["tracker-check"]))


@pytest.mark.parametrize("argv", [["run", "OPS-1"], ["run", "#1"], ["status", "abc"]])
def test_cli_rejects_a_bad_issue_without_connecting(monkeypatch, argv):
    async def connect(*a, **kw):
        raise AssertionError("connected")

    monkeypatch.setattr("factory.cli.load_config", lambda: LINEAR)
    monkeypatch.setattr("factory.cli.Client.connect", connect)
    with pytest.raises(SystemExit, match="expected 12 or BAR-12"):
        asyncio.run(main(argv))


def test_setup_job_checks_the_flow_label(fake):
    fake(FakeTracker(found(labels=["factory:quick-fix"])))
    job = ActivityEnvironment().run(issues.setup_job, SetupArgs(5, FlowName.QUICK_FIX))
    assert job.flow == FlowName.QUICK_FIX
    with pytest.raises(ApplicationError, match="with the `factory` label"):
        ActivityEnvironment().run(issues.setup_job, SETUP)


class RecordingTracker(FakeTracker):
    def __init__(self):
        super().__init__()
        self.edits = []

    def edit_labels(self, number, add, remove):
        self.edits.append((add, remove))

    def comment(self, number, body):
        pass


def test_edit_labels_swaps_flow_labels(fake):
    tracker = fake(RecordingTracker())
    ActivityEnvironment().run(issues.edit_labels, LabelChange(
        5, remove_flow_label=FlowName.QUICK_FIX, add_flow_label=FlowName.IMPLEMENT))
    assert tracker.edits == [(["factory"], ["factory:quick-fix"])]


def test_reject_job_removes_the_flow_label(monkeypatch, tmp_path):
    tracker = RecordingTracker()
    monkeypatch.setattr(human, "load_config", lambda: LINEAR)
    monkeypatch.setattr(human, "get_tracker", lambda cfg: tracker)
    job = Job("j", 5, "T", str(tmp_path), "/r", "/w", "factory/j", "main", FlowName.QUICK_FIX)
    ActivityEnvironment().run(human.reject_job, TextArgs(job, "no"))
    assert tracker.edits == [([], LABELS)]


def test_ensure_pr_without_a_spec_uses_build_md(monkeypatch, tmp_path):
    (tmp_path / "build.md").write_text("STATUS: READY\n\n## Summary\n- fixed\n")
    created = []
    monkeypatch.setattr(github, "gh_json", lambda *a: [{"number": 1, "url": "u"}] if created else [])
    monkeypatch.setattr(github, "gh", lambda *a: created.append(a))
    monkeypatch.setattr(github, "get_tracker", lambda cfg: FakeTracker())
    job = Job("j", 5, "T", str(tmp_path), "/r", "/w", "factory/j", "main", FlowName.QUICK_FIX)
    ActivityEnvironment().run(github.ensure_pr, job)
    assert created[0][-3:] == ("T", "--body", "Fixes BAR-5\n\n- fixed")


@pytest.mark.parametrize("role,decision,ok", [
    ("intake", "NEEDS-INFO", True), ("intake", "HANDOFF", False),
    ("quick-fix-intake", "HANDOFF", True), ("quick-fix-intake", "ACCEPT", True),
    ("quick-fix-intake", "NEEDS-INFO", False), ("quick-fix-intake", "REJECT", False)])
async def test_intake_decisions_depend_on_the_role(monkeypatch, tmp_path, role, decision, ok):
    async def run_agent(req):
        (tmp_path / "intake.md").write_text(f"DECISION: {decision}\nRISK: low\nSURFACES: none\n\n## Why\nx\n")
        return AgentResult()

    monkeypatch.setattr(agents, "_run_agent", run_agent)
    job = Job("j", 5, "T", str(tmp_path), "/r", "/w", "factory/j", "main", FlowName.QUICK_FIX)
    run = ActivityEnvironment().run(agents.run_intake, AgentRequest(job, role, "m"))
    if ok:
        assert (await run).decision == decision
    else:
        with pytest.raises(ApplicationError):
            await run
