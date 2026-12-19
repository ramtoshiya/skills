---
name: worker-routing
description: >-
  Shared model, effort, side, quota, urgency, retry, and escalation policy for
  starting workers. Read before the first worker spawn, and again when a task
  becomes urgent.
user-invocable: false
---

# Worker routing

The session that delegates owns the work and chooses each worker's row and side. Read
this policy once per session and carry its state through compaction. It does not
change the calling workflow's roles, candidate count, or model-family requirements.

Workers run on two sides: `claude`, the Claude models, and `gemini`, Gemini Helium
and Gemini Neon through Antigravity.

## Newest model {:#newest-model}

Every model you pass when you start a worker is the output of this skill's script.
It sits in `scripts/` next to this file:

```sh
<skill-dir>/scripts/newest-model <family>
```

- The `claude` side's families are `haiku`, `sonnet`, `opus`, and `fable`. The script
  prints the family alias, which resolves to the family's newest model.
- The `gemini` side's families are `helium` and `neon`. The script reads the
  Antigravity model catalog on standard input, which the tool's reference shows how
  to supply, and prints the newest Gemini Helium or Gemini Neon ID in it.
- Pass the output as it is. Never type a model ID yourself or copy one from memory,
  an earlier brief, or a catalog listing.
- Exit 1 with empty output means the catalog lists no model of that family. Exit 2
  means the catalog could not be read. In both cases report it, do not guess an ID,
  and route the role without the `gemini` side.

## Choose the row {:#models}

Use a search, lint, check, or script when it can answer the question. Do small
tasks yourself when your role permits. Choose a row below when work needs a worker.

Pass the row's model and effort every time you start a worker: `model` and `effort`
on an Agent call, and the model and effort options of the tool's `spawn`, which
[Route and quota](#worker-route) describes.
Without them, an Agent subagent on another model runs at that model's saved effort,
which may be `low`, and a tool's worker may run on your own model and effort.

| Row | On the `gemini` side | Work |
| --- | --- | --- |
| `sonnet` `high` | `helium` `high` | Default for workers. Covers work on an existing pattern that a check can reject (tests, a real run, a reproduction, or brief criteria): debugging once reproduced, cross-component changes on existing structure, fixed-criteria reads and summaries, and reporting that work. Split input over 100K tokens across workers |
| `opus` `high` | `neon` `xhigh` | Only for a judgment no check can reject (design questions, memos, feasibility verdicts, choosing which review findings to fix, defer, or reject, or untested areas), or work creating a new pattern later agents will copy (module boundary, layout, abstraction, convention, file format, persisted state, or public interface), as the codebase is an agent's largest input |

The first column is the `claude` side. [Route and quota](#worker-route) picks the
side. Use `fable` for `opus` only when the user asks or work is urgent
([Urgency](#urgency)). Do not pre-split. Give the unsplit task to a `sonnet`-row
worker with the rejecting check. If it finds an `opus`-row piece, it starts that
piece on the `opus` row by this skill's side choice and tool route, and finishes
the rest.

When a worker stopped, failed, or outgrew its row, or you need a cross-model seat,
read [Retries and step-ups](references/retries.md).

## Urgency {:#urgency}

Check urgency when you start a worker and whenever a user message, a failed shared
check, or a fix changes the situation. Urgency belongs to a piece of work.

| Signal | What you do |
| --- | --- |
| The user says the task is urgent or top priority | The task is urgent |
| A shared gate that every worker passes to land, such as `main`'s `./check` or a shared device, failed and stopped landing on 2 or more different branches or worktrees | Judge whether it is actually urgent. If it is, switch the work that fixes the gate and report the signal, what is blocked, what a delay costs, the row before and after, and the side. If not, change nothing |
| Anything else | Do not switch. Propose urgency to the user with the evidence |

Under the gate signal only the work that fixes the gate becomes urgent. Workers the
gate blocks keep their row and side. One session starts one fixer:

- If a worker already fixes the gate, the session that started it switches it.
- If none exists and your session has a parent, `tell` the parent and do not spawn one.
- If none exists and your session is top-level, the first session that notices spawns
  the fixer and `tell`s the other affected top-level sessions that it has taken the
  fix. Sessions told so do not spawn their own.

When work becomes urgent, judge its row again at that moment:

- Urgent work runs on the `claude` side only and never on `gemini`, whatever the pace.
  Run the quota script with `--eligible claude`.
- A `sonnet` row keeps its row. An `opus` row becomes `fable`. Urgent work does not
  use `opus`, except when a Fable usage-limit error shows that the Fable window is
  exhausted.
- Never lower a model at this moment. A worker on Helium or Neon moves to Claude by handoff:
  `sonnet` for the `sonnet` row and `fable` for the `opus` row.

Urgency ends when the user says so, or when you judge that the purpose that made the
work urgent is met. Gate urgency ends when the gate is fixed and the landing it
blocked works again, such as the shared check passing. Then judge the work's row
again by the table, as for new work, instead of stepping down one level. Keep the
worker's current side and change the model on the same thread, so a worker moved to
Claude for urgency stays on Claude. Report why urgency ended and the row before and
after.

## Route and quota {:#worker-route}

Start `claude` workers with the Agent tool. The tool you run in may supply a
`tool-reference` skill, and `spawn`, `tell`, and the other capability names here are
its entries. Use its `spawn` for `claude` workers when the Agent tool is missing.
A `gemini` worker starts only through the tool's `spawn`, with the provider, model,
and effort its reference gives. Read that reference before your first spawn. When
no tool can start a worker, follow the calling workflow's fallback.

Without a `spawn` that can start a `gemini` worker, the `gemini` side is not
eligible. Skip the quota then, and every worker runs on Claude.

A running worker cannot change side. Move it by the handoff in the tool's reference.

### Quota picks the side, never the amount of work {:#quota-never-holds-work}

The quota reading and its projections only choose which side a worker starts on. A
projection that a side runs out before its reset never changes what work happens or
when. Do not defer, shrink, split, or serialize work for it, start fewer workers,
tell a worker to save tokens, or end your own turn early. Only an actual usage-limit
error stops a request, and only a `null` `route.side` leaves a worker unstarted.
Mention the quota to the user only when a side has an active usage limit or
`route.side` is `null`.

Before you start a batch of new workers, read the quota and pipe it into
`scripts/quota-pace.py`, as the tool's reference shows. The script reads the
`gemini` side itself with `agy usage --json`, which uses no quota. With no input it
reads the `claude` side from `quotio-cli`. Pass these flags:

- `--eligible`: the sides the work may run on. A table row may run on
  `claude,gemini`. Urgent work, and a role the calling workflow ties to the Claude
  family, may run on `claude` only. A cross-model seat may run only on the side
  opposite to the one that produced the work it checks, as
  [Cross-model seats](references/retries.md#cross-family) describes.
- `--limited <side>=<time>`: once for each side that returned a usage-limit error
  in this session, with the time of the error. When the error named a limit
  shorter than the weekly one, such as Claude's 5-hour session limit or Gemini's
  5-hour limit, and the reset time it gave, pass
  `--limited <side>=<time>/<reset time>`. Antigravity quota-limit errors print
  `Resets in XhYmZs.`, which converts to `<reset time>`.
- `--work-hours <hours>`: optional expected work horizon for the cold-start
  5-hour pace gate. Defaults to `0.5` (30 minutes).
- `--current-side <side>`: optional side of a running worker stopped by a
  5-hour limit error with a reset time. Returns `route.action` (`wait` or
  `handoff`) alongside `route.side`.

Start the worker on the side in `route.side`. The script decides as follows:

- Claude's reported weekly percentage can round to 100% while requests still succeed.
  At that reading, keep Claude eligible and leave its pace status unknown unless a
  usage-limit error is active. For Gemini, a weekly reading of 100% marks it
  limited. After a usage-limit error, a side stays limited until its reading shows
  a window that started after the error or a lower reading on the same schedule. A
  flag with a reset time keeps the side limited until that time.
- Cold-start 5-hour pace gate (both `claude` and `gemini`, when the side reports a
  5-hour window): if the 5-hour window resets within 30 minutes, do not mark the
  side 5-hour-saturated because the reset falls inside the warm cache window. If
  the reset is more than 30 minutes away, compute the 5-hour pace from recent 5-hour
  window samples when available or `used / max(5.0 - reset_in_hours, 0.5)`
  otherwise. When `used + pace * min(work_hours, reset_in_hours) >= 100`, mark
  the side 5-hour-saturated for new spawns and prefer another eligible side that is
  neither limited nor 5-hour-saturated. If every eligible side is 5-hour-saturated
  (and none are actively limited), fall back to the roomiest weekly side and never
  return `null` from a projection alone.
- Among the eligible sides with a current reading and no active limit (preferring
  sides not 5-hour-saturated), if any side is expected to fit under 100% at its
  scheduled weekly reset (projected from recent pace, or current reading when pace is
  unknown), the work goes to the fitting side with the lowest expected use. If every
  eligible side is projected at or past 100% (or at 100% used), the work goes to the
  side with the most weekly quota remaining (lowest `used`), breaking ties by lower
  weekly pace per hour.
- A side without a current reading has no confirmed capacity, so it does not take
  the work while another eligible side has one.
- When no eligible side has a reading or a limit, the lookup failed, and the work
  goes to `claude` when it is eligible, otherwise to the one eligible side.

When `route.side` is `null`, no eligible side has confirmed capacity. Do not start the
worker. Tell the user which role is blocked and each side's scheduled reset from
`resets`. A calling workflow's own fallback for a seat that cannot run still applies.

A worker stopped by a usage-limit error follows the bidirectional rule (cost and
warm prompt cache come before speed, except for urgent work):

- Add the error with `--limited` and run the script for the worker's row and
  eligible sides.
- For a **weekly** limit (no reset time), or for **urgent** work (which passes
  `--eligible claude`), move now to `route.side` by the tool's handoff without
  asking the user or waiting for the reset.
- For a **5-hour** limit (with a reset time), also pass `--current-side <side>`:
  - Reset within 30 minutes: `route.action` is `wait`. Wait on the same side to
    preserve the warm prompt cache. `provider-retry` automatically resumes Claude
    Code threads, and `agy-usage` automatically resumes Antigravity threads (whose
    error reports `Resets in XhYmZs.`).
  - Reset beyond 30 minutes: `quota-pace.py` compares both sides' weekly
    `projected_at_reset` (or current weekly `used` when pace is unknown). It
    returns `handoff` to the opposite side when the opposite side fits (`< 100%`),
    `wait` on the current side when the current side fits and the opposite side
    projects to run out (`>= 100%`), and whichever side has the most weekly quota
    remaining (lowest `used`, breaking ties by lower pace per hour and keeping the
    current side on an exact tie) when both are at or projected past 100%.
- Only a `null` `route.side` leaves the role waiting with no capacity, and after
  the reset the same worker continues.

Only a person redeems a reset credit. Never redeem one or call a redemption endpoint.

When a side has an active usage limit or `route.side` is `null`, quote the script's
`why` in your report. If the script itself fails, report the specific failure once and
start new work on `claude`, unless Claude has an active usage-limit error. Then
report the role as blocked. When you compact, write each `--limited` flag and which
work is urgent into the handoff note, and leave readings and projections out. The
next batch reads the quota again.
