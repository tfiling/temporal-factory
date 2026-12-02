"""Merge and cleanup (ported from factory/bin/job `cmd_merge` and the terminal-stage cleanup), and discarding a build."""

from pathlib import Path

from temporalio import activity

from factory.activities.gate import do_gate
from factory.activities.github import gh, gh_json
from factory.core.config import load_config
from factory.core.models import GateRequest, Job, MergeRequest, MergeResult, TextArgs
from factory.core.shell import run


@activity.defn
def sync_and_merge(req: MergeRequest) -> MergeResult:
    """Sync with base, re-run the gate, merge the PR. A conflict, gate failure or
    push/merge error is returned, not raised; the PR lookup and fetch raise and are retried.

    Idempotent: an already merged PR returns merged, so a retry never merges twice.
    """
    job = req.job
    if gh_json("pr", "view", str(req.pr), "--json", "state")["state"] == "MERGED":
        return MergeResult(True)

    run(["git", "fetch", "origin", job.base], cwd=job.worktree)
    merged = run(["git", "merge", "--no-edit", f"origin/{job.base}"], cwd=job.worktree, check=False)
    if merged.returncode != 0:
        run(["git", "merge", "--abort"], cwd=job.worktree, check=False)
        return MergeResult(False, f"The branch conflicts with {job.base}:\n\n```\n{merged.stdout.strip()}\n```")

    if do_gate(GateRequest(job, req.round, merge=True)).verdict != "PASS":
        return MergeResult(False, f"The gate failed after syncing with {job.base}. "
                                  f"See round-{req.round}/merge-checks.md.")
    try:
        run(["git", "push", "origin", job.branch], cwd=job.worktree)
        if gh_json("pr", "view", str(req.pr), "--json", "isDraft")["isDraft"]:
            gh("pr", "ready", str(req.pr))
        gh("pr", "merge", str(req.pr), f"--{load_config().merge_method}")
    except RuntimeError as e:
        return MergeResult(False, f"The merge failed:\n\n```\n{e}\n```")
    run(["git", "push", "origin", "--delete", job.branch], cwd=job.repo, check=False)  # GitHub may have done it
    return MergeResult(True)


@activity.defn
def cleanup_worktree(job: Job) -> None:
    if Path(job.worktree).exists():
        run(["git", "worktree", "remove", "--force", job.worktree], cwd=job.repo, check=False)
    run(["git", "branch", "-D", job.branch], cwd=job.repo, check=False)


# What a build leaves in the job folder; discard_build moves it aside so the next flow starts clean.
BUILD_ARTIFACTS = ("build.md", "decision.md", "feedback-*.md", "round-*")


@activity.defn
def discard_build(a: TextArgs) -> str:
    """Drop the job's build so another flow can start over: close the PR (commenting `a.text`), delete the
    branch on origin and locally, remove the worktree, and move the build artifacts into `<flow>-build[-k]/`
    in the job folder. Returns that folder's name, or "" when there was nothing to move. Idempotent."""
    job = a.job
    if a.pr and gh_json("pr", "view", str(a.pr), "--json", "state")["state"] == "OPEN":
        gh("pr", "close", str(a.pr), "--comment", a.text)
    run(["git", "push", "origin", "--delete", job.branch], cwd=job.repo, check=False)  # may never have been pushed
    cleanup_worktree(job)
    d = Path(job.dir)
    staging = d / ".discarding"  # survives a retry halfway through the moves
    for path in sorted({p for pattern in BUILD_ARTIFACTS for p in d.glob(pattern)}):
        staging.mkdir(exist_ok=True)
        path.rename(staging / path.name)
    if not staging.exists():
        return ""
    name, k = f"{job.flow.value}-build", 1
    while (d / name).exists():
        k += 1
        name = f"{job.flow.value}-build-{k}"
    staging.rename(d / name)
    return name
