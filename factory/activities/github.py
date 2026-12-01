"""GitHub repo and PR activities. Issue IO goes through `trackers/`."""

import json
from pathlib import Path

from temporalio import activity
from temporalio.exceptions import ApplicationError

from factory.activities.trackers import get_tracker
from factory.core.config import data_dir, load_config, target_repo
from factory.core.models import DryRunInput, FlowName, Job, PrInfo
from factory.core.parsing import section
from factory.core.shell import run


def gh(*args: str) -> str:
    return run(["gh", *args, "-R", target_repo()]).stdout


def gh_json(*args: str):
    return json.loads(gh(*args))


def ensure_repo() -> Path:
    """The clone of TARGET_REPO at /data/repo; cloned if missing, refused if it's another repo's."""
    repo = data_dir() / "repo"
    if not (repo / ".git").exists():
        repo.parent.mkdir(parents=True, exist_ok=True)
        run(["gh", "repo", "clone", target_repo(), str(repo)])
        return repo
    origin = run(["git", "remote", "get-url", "origin"], cwd=repo).stdout.strip()
    if origin.removesuffix(".git").removesuffix("/").split("github.com")[-1].strip(":/").lower() \
            != target_repo().lower():
        raise ApplicationError(f"{repo} is a clone of {origin}, not TARGET_REPO {target_repo()}; move it "
                               f"aside (finish its jobs first) and the next job clones {target_repo()}",
                               non_retryable=True)
    return repo


@activity.defn
def setup_dry_run(inp: DryRunInput) -> Job:
    """Clone the target repo if missing and create the job folder dry-run-<key> (no issue)."""
    cfg = load_config()
    repo = ensure_repo()
    job_id = f"dry-run-{inp.key}"
    job_dir = data_dir() / "jobs" / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    return Job(id=job_id, issue=0, title=f"CI dry run of {inp.base or cfg.base_branch}", dir=str(job_dir),
               repo=str(repo), worktree=str(repo / ".worktrees" / job_id), branch=f"factory/{job_id}",
               base=inp.base or cfg.base_branch, flow=FlowName.CI_DRY_RUN, max_rounds=1)


@activity.defn
def ensure_pr(job: Job) -> PrInfo:
    """Open the draft PR from spec.md (build.md and the job title without one), or return the existing one (idempotent)."""
    def existing():
        prs = gh_json("pr", "list", "--head", job.branch, "--state", "open", "--json", "number,url")
        return PrInfo(prs[0]["number"], prs[0]["url"]) if prs else None

    if pr := existing():
        return pr
    spec = Path(job.dir) / "spec.md"
    if spec.exists():
        title = next((ln[2:].strip() for ln in spec.read_text().splitlines() if ln.startswith("# ")), job.title)
        summary = section(spec, "Summary") or ""
    else:  # a flow without a spec writer
        title, summary = job.title, section(Path(job.dir) / "build.md", "Summary") or ""
    gh("pr", "create", "--draft", "--base", job.base, "--head", job.branch, "--title", title,
        "--body", f"{get_tracker(load_config()).pr_link_line(job.issue)}\n\n{summary}")
    if pr := existing():
        return pr
    raise ApplicationError(f"PR for branch {job.branch} not found right after creation; retrying")
