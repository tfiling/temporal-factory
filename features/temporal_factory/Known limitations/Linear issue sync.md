---
type: known-limitation
status: open
created: 2026-11-29
tags: [limitations, linear, github, queue]
---

# Known limitation: Linear issue sync

Linear's GitHub issue sync mirrors issues, labels and comments in both directions between the team and `TARGET_REPO`, so the same work item exists in both trackers.
- One tracker is active at a time, so a mirrored issue runs once. But after switching `tracker`, an open mirror that still has `factory` is picked up again. Before switching, close or cancel those mirrors, or remove their label.
- Mirrored comments: a GitHub factory comment arrives in Linear without `<!-- factory -->`, authored by the operator, and still counts as the factory's (`### Factory`). A Linear factory comment reaches GitHub without the marker, so GitHub counts it as an operator reply.
- Sync also creates `factory` labels in the repo. The factory never relies on that.
