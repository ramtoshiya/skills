# Codex routing (switched off) {:#codex-routing}

No GPT subscription backs the Codex account, so do not follow this file. Every worker runs on Claude, as
[Worker routing](../SKILL.md) says. Read this only to bring GPT routing back.

## Restore {:#restore}

Commit `652a528` holds the working version. `git show 652a528:<path>` prints each file:

| Path | What it held |
| --- | --- |
| `plugins/ramtoshiya/skills/worker-routing/SKILL.md` | The GPT column of the row table, side routing, and quota flags |
| `plugins/ramtoshiya/skills/worker-routing/references/` | `quota-lookup.md`, the handoff of a running worker to another provider in the workers reference, and cross-family seats in `retries.md` |
| `plugins/ramtoshiya/skills/worker-routing/scripts/` | `quota-pace.py`, and the GPT families in `newest-model` |
| `dev/tests/plugins/` | `test_quota_pace.py` and the GPT cases in `newest-model.test.mjs` |
| `dev/automation/upstream-updates/updates.mjs` | The quota-based choice of the update worker's provider |
| `docs/agent-pack.md` | The description of that routing |

Later changes to those files are not in that commit, so merge the GPT parts into the current files instead
of checking the old ones out over them. Check model families, plan windows, and the `claudex` catalog
against the new subscription first.

## What the routing decided {:#policy}

- Two questions placed top-tier work. Oracle: can something other than the same judgment reject a wrong
  result, such as a failing test, a reproduction, a measurement, or acceptance criteria fixed in advance?
  Door: if the result is wrong, can it be undone cheaply? A file format, persisted state, a public
  interface, or a direction the user will build on is a one-way door.
- Work with no oracle, or a one-way door, stayed on Claude, as did Fable and the user's own main threads.
  Without an oracle, a GPT worker had substituted an easier requirement for the stated one, stopped before
  a working check, or dropped a working but fragile route.
- The `sonnet` `high` row could run on `terra` `high`, and oracle-checked `opus` `high` work on `sol`
  `high`, both on the `claudex` provider. The tool's `codex` provider stayed disabled.
- Under `claudex`, the Claude model aliases select GPT models.
- `quota-pace.py` picked the side for each batch of new workers. A projection never held or shrank work,
  and only a person redeemed a reset credit.
