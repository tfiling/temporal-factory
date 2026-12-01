---
type: known-limitation
status: open
created: 2026-11-28
tags: [limitations, linear, queue]
---

# Known limitation: Single Linear team

One team per deployment; issue numbers are per team. Serving several teams needs string flow inputs (workflows are drained before deploys, so no `workflow.patched` gate).
