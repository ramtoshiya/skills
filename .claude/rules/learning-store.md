---
paths:
  - "plugins/ramtoshiya-cc/hermes-learning/**"
  - "dev/automation/memory-consolidation/**"
---

# Hermes learning store

- The daily consolidation never edits another repository itself. It hands lessons that hold only inside one repository to a worker thread it starts in that repository's bb project with a new worktree. ([Memory consolidation hands repository lessons to a worktree thread in that repository instead of committing there itself](../../docs/decisions/2026-11-30-consolidation-hands-repository-lessons-to-a-worktree-thread.md))
- A lesson that holds only inside one repository goes into that repository's agent docs, not the learning store. (An agent inferred this. The owner has not confirmed it.)
