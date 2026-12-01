---
type: known-limitation
status: open
created: 2026-11-28
tags: [limitations, linear, comments]
---

# Known limitation: Linear factory-comment detection

Linear comments carry no hidden marker: a comment is the factory's when the operator wrote it and it starts with `### Factory`.
An operator reply that starts that way is taken for the factory's and doesn't count as a reply.
