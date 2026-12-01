"""Issue activities, on whichever tracker the deployment uses (ported from factory/bin/job)."""

from pathlib import Path

from temporalio import activity
from temporalio.exceptions import ApplicationError

from factory.activities.github import ensure_repo
from factory.activities.trackers import Tracker, get_tracker
from factory.core.config import FactoryConfig, data_dir, flow_for_labels, load_config, target_repo
from factory.core.issues import TrackerIssue, configured_labels, issue_key, render_issue_md, replied_since_question
from factory.core.models import (Comment, FlowName, Job, LabelChange, QueueIssue, QueueSnapshot,
                                 SetupArgs)


def _write_issue_md(job_dir: Path, tracker: Tracker, issue: TrackerIssue) -> None:
    trusted = {issue.author_id, tracker.current_user()[0]} - {None}
    (job_dir / "issue.md").write_text(render_issue_md(issue, trusted, tracker.source))


def _check_labels(cfg: FactoryConfig, tracker: Tracker) -> None:
    status = tracker.label_status(configured_labels(cfg))
    if missing := [name for name, where in status.items() if where is None]:
        scope = (f"Linear labels missing in team {cfg.tracker.team} or the workspace"
                 if cfg.tracker.kind == "linear" else f"GitHub labels missing in {target_repo()}")
        raise ApplicationError(f"{scope}: {', '.join(missing)}; create them", non_retryable=True)


@activity.defn
def setup_job(args: SetupArgs) -> Job:
    """Clone the target repo if missing, validate the issue, create the job folder and issue.md."""
    cfg = load_config()
    issue = args.issue
    flow = cfg.flows.get(args.flow)
    if not (flow and flow.label):
        raise ApplicationError(f"config.json flow {args.flow.value!r} has no label", non_retryable=True)
    repo = ensure_repo()
    tracker = get_tracker(cfg)
    _check_labels(cfg, tracker)
    found = tracker.get_issue(issue)
    if not found.open or flow.label not in found.labels:
        raise ApplicationError(f"issue {found.ref} is not open with the `{flow.label}` label",
                               non_retryable=True)
    job_id = tracker.job_id(issue, found.title)
    job_dir = data_dir() / "jobs" / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    _write_issue_md(job_dir, tracker, found)
    return Job(id=job_id, issue=issue, title=found.title, dir=str(job_dir), repo=str(repo),
               worktree=str(repo / ".worktrees" / job_id), branch=f"factory/{job_id}",
               base=cfg.base_branch, flow=args.flow, max_rounds=cfg.max_rounds, issue_ref=found.ref)


@activity.defn
def list_queue_issues() -> QueueSnapshot:
    """Open issues carrying any flow's label (v2 `cmd_queue`)."""
    cfg = load_config()
    tracker = get_tracker(cfg)
    issues = tracker.list_open(list(dict.fromkeys(f.label for f in cfg.flows.values() if f.label)))
    operator = tracker.current_user()[0]
    snapshot = [QueueIssue(i.number, cfg.labels.needs_info in i.labels,
                           replied_since_question(i, {i.author_id, operator} - {None}),
                           str(issue_key(cfg, i.number)), flow_for_labels(cfg, i.labels) or FlowName.IMPLEMENT)
                for i in sorted(issues, key=lambda i: i.number)]
    return QueueSnapshot(issues=snapshot, concurrency=cfg.concurrency)


@activity.defn
def restart_intake(job: Job) -> None:
    """The author replied, or the issue is handed to another flow: archive intake.md
    as intake-<k>.md, refresh issue.md, clear needs-info."""
    cfg = load_config()
    tracker = get_tracker(cfg)
    d = Path(job.dir)
    if (d / "intake.md").exists():  # idempotent on retry
        (d / "intake.md").rename(d / f"intake-{len(list(d.glob('intake-*.md'))) + 1}.md")
    _write_issue_md(d, tracker, tracker.get_issue(job.issue))
    tracker.edit_labels(job.issue, [], [cfg.labels.needs_info])


@activity.defn
def comment_issue(c: Comment) -> None:
    get_tracker(load_config()).comment(c.number, c.body)


@activity.defn
def edit_labels(change: LabelChange) -> None:
    cfg = load_config()
    remove = [getattr(cfg.labels, k.value) for k in change.remove]
    flow = cfg.flows.get(change.remove_flow_label) if change.remove_flow_label else None
    if flow and flow.label:  # no entry or label: nothing to remove; raising would only burn retries
        remove.append(flow.label)
    add = [getattr(cfg.labels, k.value) for k in change.add]
    if name := change.add_flow_label:
        target = cfg.flows.get(name)
        if not (target and target.label):  # skipping would strand the issue with no flow
            raise ApplicationError(f"config.json flow {name.value!r} has no label to add", non_retryable=True)
        add.append(target.label)
    get_tracker(cfg).edit_labels(change.number, add, remove)
