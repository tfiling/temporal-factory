"""create_worktree against real git: worktree lives inside the clone and stays invisible to it."""

from pathlib import Path

from factory.activities.git import create_worktree
from factory.core.models import FlowName, Job
from factory.core.shell import run


def test_worktree_inside_clone_is_excluded_and_idempotent(tmp_path):
    origin, repo = tmp_path / "origin.git", tmp_path / "repo"
    run(["git", "init", "--bare", "-b", "main", str(origin)])
    seed = tmp_path / "seed"
    run(["git", "clone", str(origin), str(seed)])
    (seed / "a.txt").write_text("a")
    run(["git", "add", "."], cwd=seed)
    run(["git", "commit", "-m", "init"], cwd=seed)
    run(["git", "push", "origin", "HEAD:main"], cwd=seed)
    run(["git", "clone", str(origin), str(repo)])

    job = Job("001-x", 1, "x", str(tmp_path / "job"), str(repo), str(repo / ".worktrees" / "001-x"),
              "factory/001-x", "main", FlowName.IMPLEMENT)
    create_worktree(job)
    create_worktree(job)  # second call is a no-op

    assert (Path(job.worktree) / "a.txt").exists()
    assert run(["git", "branch", "--show-current"], cwd=job.worktree).stdout.strip() == "factory/001-x"
    assert run(["git", "status", "--porcelain"], cwd=repo).stdout.strip() == ""  # .worktrees/ is excluded
    exclude = (repo / ".git" / "info" / "exclude").read_text().splitlines()
    assert exclude.count(".worktrees/") == 1


def test_ensure_repo_refuses_a_clone_of_another_repo(tmp_path, monkeypatch):
    import pytest
    from temporalio.exceptions import ApplicationError
    from factory.activities.github import ensure_repo
    repo = tmp_path / "repo"
    run(["git", "init", "-q", str(repo)])
    run(["git", "remote", "add", "origin", "https://github.com/o/Old.git"], cwd=repo)
    monkeypatch.setenv("FACTORY_DATA", str(tmp_path))
    monkeypatch.setenv("TARGET_REPO", "o/new")
    with pytest.raises(ApplicationError, match="not TARGET_REPO o/new") as err:
        ensure_repo()
    assert err.value.non_retryable
    for url in ("https://github.com/o/new.git", "git@github.com:O/New.git", "https://github.com/o/new"):
        run(["git", "remote", "set-url", "origin", url], cwd=repo)
        assert ensure_repo() == repo
