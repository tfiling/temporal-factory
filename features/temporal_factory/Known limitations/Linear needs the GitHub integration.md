---
type: known-limitation
status: open
created: 2026-11-28
tags: [limitations, linear, merge]
---

# Known limitation: Linear needs the GitHub integration

The factory never changes Linear states. Without the Linear GitHub integration (PR automations, Done on merge), a merged issue stays open with its `factory` label.
Close it by hand. `tracker-check` can't check the integration.
