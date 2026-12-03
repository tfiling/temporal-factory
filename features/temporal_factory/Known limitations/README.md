# Known limitations

Tech debt, gaps and limitations, one note each. One line per note here; add a line when you add a note to this folder.

## Pipeline
- [[One job per issue guard]] — the queue only blocks a second flow for jobs it tracks: not `cli run` jobs, and a UI-terminated job stays tracked.
- [[Merge by hand]] — the queue doesn't detect a PR merged on GitHub; run `factory.cli merged <issue>`.
- [[CLI reply bypasses the cap]] — `cli replied` can run one job over `concurrency`.
- [[No browser in the container]] — UI/UX reviewers read the CSS and can't render pages.
- [[Fixed model per role]] — no fallback model for each role.
- [[Human waits have no timeout]] — `needs-info`/`needs-human` waits never expire; abandoned jobs stay open until rejected or terminated.
- [[Config requires flows]] — a config without a `flows` section, or with an unknown flow name, doesn't load.

## Issue trackers
- [[Single Linear team]] — one team per deployment.
- [[One tracker per deployment]] — no mixed queue; drain the queue before switching `tracker`.
- [[Linear factory-comment detection]] — an operator comment starting with `### Factory` is taken for the factory's.
- [[Linear needs the GitHub integration]] — without it, merged issues stay open and labeled; close them by hand.
- [[Linear uploads]] — agents can't open `uploads.linear.app` links.
- [[Linear issue sync]] — two-way sync mirrors issues, labels and comments; clear open mirrors before switching `tracker`.

## Hosts, mounts and git
- [[Linux support]] — only macOS with Docker Desktop is tested; once the target repo is bind-mounted, Linux gaps (uid/ownership, `safe.directory`, SELinux, worktree paths) apply.
- [[worktree paths on the mounted repo]] — once the target repo is bind-mounted, job worktrees are registered under container paths (`/data/repo/.worktrees/...`), so host-side `git worktree prune` can delete live ones, and `cleanup_worktree` deletes `factory/*` branches in the host checkout.
- [[SSH git remotes]] — the worker has no `ssh` binary or keys, so an SSH `origin` (`git@github.com:...`) fails on fetch and push; HTTPS only until the mount feature lands.
- [[Shared postgres volume name]] — a second Compose project mounts the same database and can corrupt it

## Temporal server
- [[Schema setup hides errors]] — `temporal-schema` swallows all `create-database`/`setup-schema` errors; failures surface later from `update-schema` without the cause.
- [[Temporal healthcheck checks only the port]] — `nc -z` marks `temporal` healthy when the port opens, before the server is ready.
