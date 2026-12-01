---
type: known-limitation
status: open
created: 2026-11-28
tags: [limitations, linear, github, queue]
---

# Known limitation: One tracker per deployment

GitHub and Linear issues can't share a queue. Switching `tracker` while jobs are open breaks those jobs, so drain the queue first.
