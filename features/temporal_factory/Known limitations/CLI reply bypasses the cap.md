---
type: known-limitation
status: open
created: 2026-12-01
tags: [queue, cli]
---

# CLI reply bypasses the cap

`factory.cli replied` signals the job directly, without the queue's concurrency check, so it can put the queue over `concurrency`. The job reports back once resumed, and the queue starts nothing new until it's under the cap.
