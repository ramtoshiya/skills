---
paths:
  - "plugins/ramtoshiya-cc/hermes-learning/**"
  - "dev/automation/memory-consolidation/**"
---

# Hermes learning store

- The daily consolidation never edits another repository itself. It hands lessons that hold only inside one repository to a worker thread it starts in that repository's bb project with a new worktree. ([Memory consolidation hands repository lessons to a worktree thread in that repository instead of committing there itself](../../docs/decisions/2026-11-30-consolidation-hands-repository-lessons-to-a-worktree-thread.md))
- A lesson that holds only inside one repository goes into that repository, not the learning store, first as a change that makes it unnecessary: a tool fix, an error that names the fix, a type, a test, or a check. Only a lesson that needs judgement becomes prose in its agent docs. ([Agents turn repository lessons and decisions into checks and code before prose, through this repository and not the pstack-mode fork](../../docs/decisions/2026-12-06-stop-instruction-prose-without-forking-pstack-mode.md))
