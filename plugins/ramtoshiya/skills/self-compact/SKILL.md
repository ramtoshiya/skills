---
name: self-compact
description: >-
  Compact this conversation at a boundary you choose and resume without the user. Use when a
  "Context budget" notice says to compact, or when the user asks you to compact yourself and keep
  working. Covers Claude Code in BB and Paseo.
---

# Self-compact

Claude Code compacts on its own when the context nears its window, often in the
middle of a step. This skill compacts earlier, at a point you choose, and carries the task across the
compaction in a handoff note.

## Pick the boundary {:#boundary}

- Finish the step in progress first: the edit, the test run, the commit. Never compact with a file
  half edited or a command whose result you have not read.
- If the task will be done within a few more tool calls, finish it instead of compacting.
- Do not wait for a perfect moment. Each later warning means less room before automatic compaction.

## Write the handoff note {:#handoff}

Write the note to the path the budget warning names. Without a
warning, create a file with `mktemp -t handoff`. Never put it inside a repository. Overwrite an
older note rather than append.

The note is the only reliable state after compaction, so write it for a reader who saw nothing:

- The goal and the check that proves it is done.
- The user's instructions and constraints that still apply, quoted when wording matters.
- What is done, with commit hashes and files changed.
- The exact next step, then the remaining steps.
- Decisions already made and why, so they are not reopened.
- Open questions for the user, and anything you must not do.

## Compact and resume {:#compact}

When `PASEO_AGENT_ID` is set, read [references/paseo.md](references/paseo.md) and follow it.
Otherwise, when the tool you run in supplies a `tool-reference` skill with a `compact` entry,
follow that entry. Otherwise, use the Other hosts section.

### Other hosts {:#other-hosts}

Without a supported host control, keep the handoff note current and continue working. Automatic
compaction is the fallback, and the hook points you to the note after it. Use the same fallback
if scheduling compaction fails.

## After compaction {:#after}

Read the handoff note before anything else and continue from its next step without asking whether
to continue. When the task in the note is finished, delete the note.
