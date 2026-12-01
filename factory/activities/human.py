"""Escalation, feedback and rejection (ported from `escalate`, `cmd_feedback`, `cmd_reject` in factory/bin/job)."""

import json
from pathlib import Path

from temporalio import activity

from factory.activities.github import gh
from factory.activities.trackers import Tracker, get_tracker
from factory.activities.trackers.github import MARKER
from factory.core.config import load_config
from factory.core.issues import mention
from factory.core.models import EscalateArgs, TextArgs
from factory.core.shell import run


def _operator(tracker: Tracker) -> str:
    return mention(tracker.source, tracker.current_user()[1])


@activity.defn
def escalate_job(a: EscalateArgs) -> None:
    """Record decision.md, mark the PR ready, comment, and label the issue for a human."""
    if a.write_decision:
        (Path(a.job.dir) / "decision.md").write_text(f"ESCALATE\n\n## Why\n{a.why}\n")
    body = f"### Factory: needs a human\n\n{a.why}"
    cfg = load_config()
    tracker = get_tracker(cfg)
    if a.pr:
        if _is_draft(a.pr):
            gh("pr", "ready", str(a.pr))
        gh("pr", "comment", str(a.pr), "--body", f"{MARKER}\n{body}")
    else:
        tracker.comment(a.job.issue, body)
    tracker.edit_labels(a.job.issue, [cfg.labels.needs_human], [])


def _is_draft(pr: int) -> bool:
    return json.loads(gh("pr", "view", str(pr), "--json", "isDraft"))["isDraft"]


@activity.defn
def write_feedback(a: TextArgs) -> int:
    """Save a human's feedback as feedback-<k>.md, clear the needs-human label, return k."""
    cfg = load_config()
    tracker = get_tracker(cfg)
    d = Path(a.job.dir)
    k = len(list(d.glob("feedback-*.md"))) + 1
    path = d / f"feedback-{k}.md"
    if not path.exists():  # idempotent on retry
        path.write_text(f"# Feedback {k}\n\nFrom {_operator(tracker)} after the job escalated.\n\n{a.text.strip()}\n")
    tracker.edit_labels(a.job.issue, [], [cfg.labels.needs_human])
    return k


@activity.defn
def reject_job(a: TextArgs) -> None:
    """Write rejection.md, comment, drop the labels, close the PR and delete the branch."""
    cfg = load_config()
    tracker = get_tracker(cfg)
    labels = cfg.labels
    (Path(a.job.dir) / "rejection.md").write_text(
        f"REJECTED\n\nBy {_operator(tracker)} while the job was waiting.\n\n{a.text.strip()}\n")
    tracker.comment(a.job.issue, f"### Factory: rejected\n\n{a.text.strip()}")
    flow = cfg.flows.get(a.job.flow)
    remove = [labels.queue, labels.needs_info, labels.needs_human, *([flow.label] if flow and flow.label else [])]
    tracker.edit_labels(a.job.issue, [], list(dict.fromkeys(remove)))
    if a.pr:
        gh("pr", "close", str(a.pr))
        run(["git", "push", "origin", "--delete", a.job.branch], cwd=a.job.repo, check=False)
