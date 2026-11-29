"""trackers/linear.py against a fake `graphql`."""

import io
import json
import urllib.error

import pytest
from temporalio.exceptions import ApplicationError

from factory.activities.trackers import linear

VIEWER = {"id": "op", "displayName": "galtfilin"}


def page(nodes, cursor=None):
    return {"nodes": nodes, "pageInfo": {"hasNextPage": bool(cursor), "endCursor": cursor}}


def comment(user, body="hi", at="2"):
    return {"body": body, "createdAt": at, "user": {"id": user, "displayName": user} if user else None}


def node(number=5, state="unstarted", archived=None, comments=(), labels=("factory",), cursor=None, creator="ann"):
    return {"id": f"uuid-{number}", "identifier": f"BAR-{number}", "number": number, "title": "Do X!",
            "description": None, "url": "https://x", "archivedAt": archived, "state": {"type": state},
            "creator": {"id": creator, "displayName": creator} if creator else None,
            "labels": page([{"id": f"id-{n}", "name": n} for n in labels]), "comments": page(list(comments), cursor)}


def label(id, name, group=False, parent=None):
    return {"id": id, "name": name, "isGroup": group, "parent": parent}


@pytest.fixture
def api(monkeypatch):
    """`api[operation]` is a response, or a function of the variables; `api.calls` records requests."""
    class Api(dict):
        calls = []

    api = Api(Viewer={"viewer": VIEWER}, Team={"teams": {"nodes": [{"id": "t", "name": "Barav"}]}},
              TeamLabels={"team": {"labels": page([label("team-factory", "factory"),
                                                   label("grouped", "factory:needs-human", parent={"id": "g"})])}},
              WorkspaceLabels={"issueLabels": page([label("ws-factory", "factory"),
                                                    label("ws-info", "factory:needs-info")])},
              Comment={"commentCreate": {"success": True}}, EditLabels={"issueUpdate": {"success": True}})
    api.calls = []

    def graphql(query, variables=None):
        operation = query.split()[1].split("(")[0]
        api.calls.append((operation, variables))
        response = api[operation]
        return response(variables) if callable(response) else response

    monkeypatch.setattr(linear, "graphql", graphql)
    return api


def tracker():
    return linear.LinearTracker("BAR")


@pytest.mark.parametrize("state,archived,open", [
    ("triage", None, True), ("backlog", None, True), ("unstarted", None, True), ("started", None, True),
    ("completed", None, False), ("canceled", None, False), ("started", "2026-01-01", False)])
def test_open_issues(api, state, archived, open):
    api["Issue"] = {"issue": node(state=state, archived=archived)}
    assert tracker().get_issue(5).open is open


def test_issue_mapping_joins_comment_pages_and_drops_bots(api):
    api["Issue"] = {"issue": node(creator=None, comments=[comment(None), comment("ann", "second", "3")], cursor="c")}
    api["More"] = {"issue": {"comments": page([comment("op", "### Factory intake: ACCEPT", "1")])}}
    issue = tracker().get_issue(5)
    assert (issue.ref, issue.number, issue.author_id, issue.body, issue.labels) == (
        "BAR-5", 5, None, None, ["factory"])
    assert [(c.author_name, c.from_factory) for c in issue.comments] == [("op", True), ("ann", False)]
    assert ("More", {"id": "uuid-5", "after": "c"}) in api.calls


@pytest.mark.parametrize("author,body,factory", [
    ("op", "### Factory: rejected\n\nno", True), ("op", "please retry", False),
    ("ann", "### Factory: rejected", False)])
def test_factory_comment_detection(author, body, factory):
    assert linear.is_factory_comment(author, body, "op") is factory


def test_list_open_paginates_and_dedupes(api):
    api["Queue"] = lambda v: {"issues": page([node(1), node(2)], "next") if v["after"] is None
                              else page([node(2), node(3), node(4, state="duplicate")])}
    assert [i.number for i in tracker().list_open(["factory"])] == [1, 2, 3]
    assert [c for c, _ in api.calls].count("Queue") == 2


def test_issue_not_found(api):
    def missing(_):
        raise linear._error(200, [{"message": "Entity not found: Issue", "extensions": {"code": "INPUT_ERROR"}}])

    api["Issue"] = missing
    with pytest.raises(ApplicationError) as err:
        tracker().get_issue(99)
    assert err.value.message == "Linear issue BAR-99 not found in team BAR" and err.value.non_retryable


def test_moved_issue_is_not_found(api):
    api["Issue"] = {"issue": node() | {"identifier": "OPS-1"}}
    with pytest.raises(ApplicationError, match="BAR-5 not found"):
        tracker().get_issue(5)


def test_label_resolution(api):
    t = tracker()
    assert t.label_status(["factory", "factory:needs-info", "factory:needs-human"]) == {
        "factory": "team", "factory:needs-info": "workspace", "factory:needs-human": None}
    assert t._label_id("factory") == "team-factory"
    with pytest.raises(ApplicationError) as err:
        t._label_id("factory:needs-human")
    assert err.value.non_retryable


def test_unknown_team(api):
    api["Team"] = {"teams": {"nodes": []}}
    with pytest.raises(ApplicationError, match="unknown Linear team BAR"):
        tracker().describe()


def test_edit_labels_sends_only_the_needed_ids(api):
    api["Issue"] = {"issue": node(labels=["factory", "Bug"])}
    t = tracker()
    t.edit_labels(5, ["factory", "factory:needs-info"], ["factory", "factory:needs-human"])
    assert api.calls[-1] == ("EditLabels", {"id": "uuid-5", "added": ["ws-info"], "removed": ["id-factory"]})
    api.calls.clear()
    t.edit_labels(5, ["factory"], ["factory:needs-human"])
    assert [c for c, _ in api.calls] == ["Issue"]  # nothing to change


def test_comment_is_posted_as_is(api):
    api["Issue"] = {"issue": node()}
    tracker().comment(5, "### Factory: rejected")
    assert api.calls[-1] == ("Comment", {"issueId": "uuid-5", "body": "### Factory: rejected"})


@pytest.mark.parametrize("status,code,message,retry", [
    (401, "AUTHENTICATION_ERROR", "Authentication required", False), (401, None, "nope", False),
    (200, "FORBIDDEN", "forbidden", False), (200, "INPUT_ERROR", "Entity not found: Issue", False),
    (429, None, "slow down", True), (400, "RATELIMITED", "Rate limit exceeded", True),
    (500, None, "boom", True), (503, None, "upstream not found", True)])
def test_http_error_mapping(monkeypatch, status, code, message, retry):
    body = json.dumps({"errors": [{"message": message, "extensions": {"code": code}}]}).encode()

    def urlopen(request, timeout):
        assert request.get_header("Authorization") == "key"
        if status != 200:
            raise urllib.error.HTTPError(linear.API, status, "x", {}, io.BytesIO(body))
        response = io.BytesIO(body)
        response.status = 200
        return response

    monkeypatch.setenv("LINEAR_API_KEY", "key")
    monkeypatch.setattr(linear.urllib.request, "urlopen", urlopen)
    with pytest.raises(ApplicationError, match=message) as err:
        linear.graphql("query Viewer { viewer { id } }")
    assert err.value.non_retryable is not retry


def test_network_errors_are_retryable(monkeypatch):
    def urlopen(request, timeout):
        raise urllib.error.URLError("no route")

    monkeypatch.setenv("LINEAR_API_KEY", "key")
    monkeypatch.setattr(linear.urllib.request, "urlopen", urlopen)
    with pytest.raises(ApplicationError, match="no route") as err:
        linear.graphql("query Viewer { viewer { id } }")
    assert not err.value.non_retryable


def test_pr_link_line_and_job_id():
    assert tracker().pr_link_line(5) == "Fixes BAR-5"
    assert tracker().job_id(5, "Do X!") == "bar-5-do-x"
