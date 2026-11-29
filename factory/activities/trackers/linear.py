"""Linear issues of one team through the GraphQL API.

Linear may not keep HTML comments, so factory comments carry no marker (see `is_factory_comment`). The
factory never changes workflow states: the Linear GitHub integration does, from the PR's `Fixes <ref>`.
"""

import functools
import http.client
import json
import os
import urllib.error
import urllib.request

from temporalio.exceptions import ApplicationError

from factory.core.issues import IssueComment, TrackerIssue, slugify

API = "https://api.linear.app/graphql"
OPEN_STATES = {"triage", "backlog", "unstarted", "started"}
NOT_FOUND = "LinearNotFound"

# Linear rejects queries above 10,000 complexity points, so a list of 100 issues takes short nested pages
# and fetches the rest per issue.
ONE_PAGE = {"labels": 100, "comments": 100}
LIST_PAGE = {"labels": 20, "comments": 25}
NESTED = {"labels": "id name", "comments": "body createdAt user { id displayName }"}


def _connection(name: str, first: int, after: str = "") -> str:
    return f"{name}(first: {first}{after}) {{ nodes {{ {NESTED[name]} }} pageInfo {{ hasNextPage endCursor }} }}"


def _fields(page: dict) -> str:
    return ("id identifier number title description url archivedAt state { type } creator { id displayName } "
            + " ".join(_connection(name, first) for name, first in page.items()))


ISSUE = f"query Issue($id: String!) {{ issue(id: $id) {{ {_fields(ONE_PAGE)} }} }}"
MORE = {name: f"query More($id: String!, $after: String) {{ issue(id: $id) "
              f"{{ {_connection(name, 100, ', after: $after')} }} }}" for name in NESTED}
LIST = f"""query Queue($team: String!, $labels: [String!]!, $after: String) {{
  issues(first: 100, after: $after, filter: {{ team: {{ key: {{ eq: $team }} }},
         labels: {{ some: {{ name: {{ in: $labels }} }} }},
         state: {{ type: {{ nin: ["completed", "canceled"] }} }} }}) {{
    nodes {{ {_fields(LIST_PAGE)} }} pageInfo {{ hasNextPage endCursor }} }} }}"""
TEAM = "query Team($team: String!) { teams(filter: { key: { eq: $team } }) { nodes { id name } } }"
LABEL_PAGE = "nodes { id name isGroup parent { id } } pageInfo { hasNextPage endCursor }"
TEAM_LABELS = (f"query TeamLabels($id: String!, $after: String) {{ team(id: $id) "
               f"{{ labels(first: 100, after: $after) {{ {LABEL_PAGE} }} }} }}")
WORKSPACE_LABELS = (f"query WorkspaceLabels($after: String) {{ issueLabels(first: 100, after: $after, "
                    f"filter: {{ team: {{ null: true }} }}) {{ {LABEL_PAGE} }} }}")
VIEWER = "query Viewer { viewer { id displayName } }"
COMMENT = ("mutation Comment($issueId: String!, $body: String!) "
           "{ commentCreate(input: { issueId: $issueId, body: $body }) { success } }")
EDIT_LABELS = ("mutation EditLabels($id: String!, $added: [String!], $removed: [String!]) "
               "{ issueUpdate(id: $id, input: { addedLabelIds: $added, removedLabelIds: $removed }) { success } }")


def _error(status: int, errors: list[dict]) -> ApplicationError:
    """Auth and not-found errors can't succeed on retry; everything else (rate limit, 5xx, ...) is retried."""
    codes = {(e.get("extensions") or {}).get("code") for e in errors}
    message = "; ".join(e.get("message", "") for e in errors) or f"HTTP {status}"
    limited = status == 429 or "RATELIMITED" in codes or status >= 500
    not_found = not limited and "not found" in message.lower()
    fatal = not limited and (not_found or status == 401 or bool(codes & {"AUTHENTICATION_ERROR", "FORBIDDEN"}))
    return ApplicationError(f"Linear: {message}", type=NOT_FOUND if not_found else None, non_retryable=fatal)


def graphql(query: str, variables: dict | None = None) -> dict:
    key = os.environ.get("LINEAR_API_KEY")
    if not key:
        raise ApplicationError("LINEAR_API_KEY is not set (.env)", non_retryable=True)
    request = urllib.request.Request(
        API, data=json.dumps({"query": query, "variables": variables or {}}).encode(),
        headers={"Authorization": key, "Content-Type": "application/json"})  # personal keys take no `Bearer`
    try:
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                status, payload = response.status, json.load(response)
        except urllib.error.HTTPError as e:
            status, raw = e.code, e.read()
            try:
                payload = json.loads(raw)
            except ValueError:
                payload = {}
    except (OSError, http.client.HTTPException, ValueError) as e:  # network errors, truncated responses
        raise ApplicationError(f"Linear request failed: {e}") from e
    if status != 200 or payload.get("errors"):
        raise _error(status, payload.get("errors") or [])
    return payload["data"]


def is_factory_comment(author_id: str, body: str, operator_id: str) -> bool:
    """The factory comments as the operator and starts every comment with `### Factory`."""
    return author_id == operator_id and body.startswith("### Factory")


def _pages(fetch, first: dict | None = None):
    """Every node of a connection; `fetch(cursor)` returns one page."""
    page = first or fetch(None)
    while True:
        yield from page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            return
        page = fetch(page["pageInfo"]["endCursor"])


class LinearTracker:
    """Caches the team, viewer, label ids and issue UUIDs for the life of the process."""

    source = "Linear"

    def __init__(self, team: str) -> None:
        self.team = team
        self._team: dict | None = None
        self._viewer: tuple[str, str] | None = None
        self._labels: dict[str, tuple[str, str]] = {}  # name -> (id, "team" | "workspace")
        self._uuids: dict[int, str] = {}

    def _team_info(self) -> dict:
        if self._team is None:
            nodes = graphql(TEAM, {"team": self.team})["teams"]["nodes"]
            if not nodes:
                raise ApplicationError(f"unknown Linear team {self.team}", non_retryable=True)
            self._team = nodes[0]
        return self._team

    def describe(self) -> str:
        return f"linear, team {self.team} ({self._team_info()['name']})"

    def current_user(self) -> tuple[str, str]:
        if self._viewer is None:
            viewer = graphql(VIEWER)["viewer"]
            self._viewer = viewer["id"], viewer["displayName"]
        return self._viewer

    def _fetch(self, number: int) -> dict:
        ref = f"{self.team}-{number}"
        missing = ApplicationError(f"Linear issue {ref} not found in team {self.team}", non_retryable=True)
        try:
            node = graphql(ISSUE, {"id": ref})["issue"]
        except ApplicationError as e:
            if e.type == NOT_FOUND:
                raise missing from e
            raise
        if node["identifier"] != ref:  # an old identifier of an issue moved to another team
            raise missing
        self._uuids[number] = node["id"]
        return node

    def _all(self, node: dict, name: str) -> list[dict]:
        def fetch(after):
            return graphql(MORE[name], {"id": node["id"], "after": after})["issue"][name]

        return list(_pages(fetch, node[name]))

    def _issue(self, node: dict) -> TrackerIssue:
        operator = self.current_user()[0]
        comments = [IssueComment(c["user"]["id"], c["user"]["displayName"], c["body"], c["createdAt"],
                                 is_factory_comment(c["user"]["id"], c["body"], operator))
                    for c in self._all(node, "comments") if c["user"]]  # no user: bots and integrations
        number = int(node["number"])
        self._uuids[number] = node["id"]
        creator = node["creator"] or {}
        return TrackerIssue(
            number, node["identifier"], node["title"], node["description"], node["url"], creator.get("id"),
            creator.get("displayName"), node["state"]["type"] in OPEN_STATES and not node["archivedAt"],
            [label["name"] for label in self._all(node, "labels")], sorted(comments, key=lambda c: c.created_at))

    def get_issue(self, number: int) -> TrackerIssue:
        return self._issue(self._fetch(number))

    def list_open(self, labels: list[str]) -> list[TrackerIssue]:
        def fetch(after):
            return graphql(LIST, {"team": self.team, "labels": labels, "after": after})["issues"]

        found = {node["id"]: node for node in _pages(fetch)}
        return [issue for node in found.values() if (issue := self._issue(node)).open]

    def comment(self, number: int, body: str) -> None:
        if number not in self._uuids:
            self._fetch(number)
        if not graphql(COMMENT, {"issueId": self._uuids[number], "body": body})["commentCreate"]["success"]:
            raise ApplicationError(f"Linear: commenting on {self.team}-{number} failed")

    def _load_labels(self) -> None:
        team_id = self._team_info()["id"]

        def team(after):
            return graphql(TEAM_LABELS, {"id": team_id, "after": after})["team"]["labels"]

        def workspace(after):
            return graphql(WORKSPACE_LABELS, {"after": after})["issueLabels"]

        labels = {}
        for where, fetch in (("workspace", workspace), ("team", team)):  # a team label wins
            for node in _pages(fetch):
                if not node["isGroup"] and not node["parent"]:  # an issue takes one label per group
                    labels[node["name"]] = node["id"], where
        self._labels = labels

    def label_status(self, names: list[str]) -> dict[str, str | None]:
        self._load_labels()
        return {n: self._labels[n][1] if n in self._labels else None for n in names}

    def _label_id(self, name: str) -> str:
        if name not in self._labels:
            self._load_labels()
        if name not in self._labels:
            raise ApplicationError(f"Linear label {name} not found in team {self.team} or the workspace",
                                   non_retryable=True)
        return self._labels[name][0]

    def edit_labels(self, number: int, add: list[str], remove: list[str]) -> None:
        node = self._fetch(number)
        current = {label["name"]: label["id"] for label in self._all(node, "labels")}
        added = [self._label_id(n) for n in dict.fromkeys(add) if n not in current]
        removed = [current[n] for n in dict.fromkeys(remove) if n in current]
        if not (added or removed):
            return
        result = graphql(EDIT_LABELS, {"id": node["id"], "added": added, "removed": removed})
        if not result["issueUpdate"]["success"]:
            raise ApplicationError(f"Linear: editing the labels of {self.team}-{number} failed")

    def job_id(self, number: int, title: str) -> str:
        return f"{self.team.lower()}-{number}-{slugify(title)}"

    def pr_link_line(self, number: int) -> str:
        return f"Fixes {self.team}-{number}"


@functools.cache
def linear_tracker(team: str) -> LinearTracker:
    return LinearTracker(team)
