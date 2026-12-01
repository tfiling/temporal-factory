---
type: task
status: todo
created: 2026-12-01
tags: [intake, rejection]
related: "[[Implement]]"
---

# Recreated issue context

When intake rejects an issue, its comment (`## Reopening` in `factory/prompts/intake.md`) asks the author to open a new issue with a justification that links to the rejected one. The new issue's intake can't follow that link. It sees only the link text and the author's justification, not the rejected issue or the reasons intake gave for rejecting it.

## Why
- Agents have no tracker access. Intake reads `issue.md`, which `setup_job` renders from the new issue's body and trusted comments (`render_issue_md`).
- The earlier decision lives in the old job folder (`/data/jobs/<old job id>/intake.md`). Intake isn't given that folder (`add_dirs` holds only the current job's).

## Idea
- `setup_job` finds a link to an issue in the same tracker (`#n` or `TEAM-n`). If that issue's comments include a factory intake REJECT, it adds the rejected issue to `issue.md`: the body, the trusted comments and the rejection comment, quoted as data like the rest of the file.
- The intake prompt then judges the justification against the earlier rejection's reasons, and doesn't reject just because an earlier issue was rejected.

## Open questions
- Follow only the first link, or every link in the body?
- Should it take the rejected issue's whole thread, or only the rejection comment?
