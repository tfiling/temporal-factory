"""The issue tracker behind a deployment (config `tracker`): reading issues, comments, labels, operator.

Repo and PR IO always uses GitHub and stays out of here.
"""

from typing import Protocol

from factory.core.config import FactoryConfig
from factory.core.issues import TrackerIssue


class Tracker(Protocol):
    source: str  # "GitHub" | "Linear"

    def describe(self) -> str: ...  # one line for tracker-check
    def get_issue(self, number: int) -> TrackerIssue: ...
    def list_open(self, labels: list[str]) -> list[TrackerIssue]: ...  # open issues with ANY label, deduped
    def comment(self, number: int, body: str) -> None: ...  # a factory comment
    def edit_labels(self, number: int, add: list[str], remove: list[str]) -> None: ...
    def label_status(self, names: list[str]) -> dict[str, str | None]: ...  # "team" | "workspace" | "ok"; None: missing
    def current_user(self) -> tuple[str, str]: ...  # the operator: (id, display name)
    def job_id(self, number: int, title: str) -> str: ...
    def pr_link_line(self, number: int) -> str: ...  # first line of the PR body


def get_tracker(cfg: FactoryConfig) -> Tracker:
    # Imported here: the GitHub tracker imports factory.activities.github, which imports this module.
    if cfg.tracker.kind == "linear":
        from factory.activities.trackers.linear import linear_tracker
        return linear_tracker(cfg.tracker.team)
    from factory.activities.trackers.github import GitHubTracker
    return GitHubTracker()
