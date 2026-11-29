"""GitHub issues through the gh CLI. Factory comments carry a hidden MARKER."""

from factory.activities.github import gh, gh_json
from factory.core.config import target_repo
from factory.core.issues import IssueComment, TrackerIssue, slugify
from factory.core.shell import run

MARKER = "<!-- factory -->"
FIELDS = "number,title,body,author,labels,state,url,comments"


def _issue(data: dict) -> TrackerIssue:
    author = data["author"]["login"]
    comments = [IssueComment(c["author"]["login"], c["author"]["login"], c["body"].removeprefix(MARKER),
                             c["createdAt"], c["body"].startswith(MARKER))
                for c in data["comments"]]
    return TrackerIssue(data["number"], f"#{data['number']}", data["title"], data["body"], data["url"], author,
                        author, data["state"] == "OPEN", [label["name"] for label in data["labels"]], comments)


class GitHubTracker:
    source = "GitHub"

    def describe(self) -> str:
        return f"github, repo {target_repo()}"

    def get_issue(self, number: int) -> TrackerIssue:
        return _issue(gh_json("issue", "view", str(number), "--json", FIELDS))

    def list_open(self, labels: list[str]) -> list[TrackerIssue]:
        found = {i["number"]: i for label in labels
                 for i in gh_json("issue", "list", "--label", label, "--state", "open", "--limit", "200",
                                  "--json", FIELDS)}
        return [_issue(i) for i in found.values()]

    def comment(self, number: int, body: str) -> None:
        gh("issue", "comment", str(number), "--body", f"{MARKER}\n{body}")

    def edit_labels(self, number: int, add: list[str], remove: list[str]) -> None:
        args = ["issue", "edit", str(number)]
        if add:
            args += ["--add-label", ",".join(add)]
        if remove:
            args += ["--remove-label", ",".join(dict.fromkeys(remove))]
        gh(*args)

    def label_status(self, names: list[str]) -> dict[str, str | None]:
        # GitHub label names are case-insensitive.
        have = {label["name"].casefold() for label in gh_json("label", "list", "--json", "name", "--limit", "500")}
        return {n: "ok" if n.casefold() in have else None for n in names}

    def current_user(self) -> tuple[str, str]:
        login = run(["gh", "api", "user", "--jq", ".login"]).stdout.strip()
        return login, login

    def job_id(self, number: int, title: str) -> str:
        return f"{number:03d}-{slugify(title)}"

    def pr_link_line(self, number: int) -> str:
        return f"Closes #{number}"
