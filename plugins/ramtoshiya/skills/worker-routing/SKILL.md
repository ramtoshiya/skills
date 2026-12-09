---
name: worker-routing
description: >-
  Shared model, effort, usage-limit, urgency, retry, and escalation policy for
  starting workers. Read before the first worker spawn, and again when a task
  becomes urgent.
user-invocable: false
---

# Worker routing

The session that delegates owns the work and chooses each worker's row. Read this
policy once per session and carry its state through compaction. It does not change
the calling workflow's roles, candidate count, or model-family requirements.

Every worker runs on Claude. No GPT subscription is available, so the former GPT
routing is parked in [Codex routing](references/codex-routing.md). Do not follow it.

## Newest model {:#newest-model}

Every model you pass when you start a worker is the output of this skill's script.
It sits in `scripts/` next to this file:

```sh
<skill-dir>/scripts/newest-model <family>
```

The families are `haiku`, `sonnet`, `opus`, and `fable`. Pass the output as it is.
Never type a model ID yourself or copy one from memory, an earlier brief, or a
catalog listing. The script prints the family alias, which resolves to the family's
newest model.

## Choose the row {:#models}

Use a search, lint, check, or script when it can answer the question. Do small
tasks yourself when your role permits. Choose a row below when work needs a worker.

Pass the row's model and effort every time you start a worker: `model` and `effort`
on an Agent call, and the model and effort options of the tool's `spawn`, which
[Start route](#worker-route) describes.
Without them, an Agent subagent on another model runs at that model's saved effort,
which may be `low`, and a tool's worker may run on your own model and effort.

| Row | Work |
| --- | --- |
| `sonnet` `high` | The default for implementation: the brief states the behavior and acceptance criteria, the change stays inside one component, and no design decision is open. Also sorting and summarizing results against fixed criteria, and reads that need interpretation, including explanations, research, calculations, and reconciling mismatches, even when read-only. Split input over about 100K tokens across several workers |
| `opus` `high` | Top-tier work: judgment such as design questions and memos, choosing a file format or persisted state, verdicts on whether something can be done, deciding which review findings to fix, defer, or reject, and conclusions that go to the user. Also reviews that reproduce each finding, debugging, changes across components, concurrency, recovery, and security checks |

Use `fable` in place of `opus` only when the user asks for it or the work is urgent,
as [Urgency](#urgency) describes. When a piece of work fits no row, split it instead
of picking a combination in between.

When a worker stopped, failed, or seems to have outgrown its row, or a workflow needs
a seat outside the Claude family, read [Retries and step-ups](references/retries.md).

## Urgency {:#urgency}

Check urgency when you start a worker and whenever a user message, a failed shared
check, or a fix changes the situation. Urgency belongs to a piece of work.

| Signal | What you do |
| --- | --- |
| The user says the task is urgent or top priority | The task is urgent |
| A shared gate that every worker passes to land, such as `main`'s `./check` or a shared device, failed and stopped landing on 2 or more different branches or worktrees | Judge whether it is actually urgent. If it is, switch the work that fixes the gate and report the signal, what is blocked, what a delay costs, and the row before and after. If not, change nothing |
| Anything else | Do not switch. Propose urgency to the user with the evidence |

Under the gate signal only the work that fixes the gate becomes urgent. Workers the
gate blocks keep their row. One session starts one fixer:

- If a worker already fixes the gate, the session that started it switches it.
- If none exists and your session has a parent, `tell` the parent and do not spawn one.
- If none exists and your session is top-level, the first session that notices spawns
  the fixer and `tell`s the other affected top-level sessions that it has taken the
  fix. Sessions told so do not spawn their own.

When work becomes urgent, judge its row again at that moment:

- A `sonnet` row keeps its row. An `opus` row becomes `fable`. Urgent work does not
  use `opus`, except when a Fable usage-limit error shows that the Fable window is
  exhausted.
- Never lower a model at this moment.

Urgency ends when the user says so, or when you judge that the purpose that made the
work urgent is met. Gate urgency ends when the gate is fixed and the landing it
blocked works again, such as the shared check passing. Then judge the work's row
again by the table, as for new work, instead of stepping down one level. Change the
model on the same thread, as the tool's reference describes for workers.
Report why urgency ended and the row before and after.

## Start route and usage limits {:#worker-route}

Start workers with the Agent tool. The tool you run in may supply a `tool-reference`
skill, and `spawn`, `tell`, and the other capability names here are its entries. Use its
`spawn` when the Agent tool is missing, and for every worker from a `claudex` session,
where the Claude aliases on an Agent call select GPT models. When neither can start a
worker, follow the calling workflow's fallback.

### Only a usage limit stops work {:#quota-never-holds-work}

Starting a worker needs no quota reading. A quota reading or projection never changes
what work happens or when. Do not defer, shrink, split, or serialize work for it,
start fewer workers, tell a worker to save tokens, or end your own turn early. Only
an actual usage-limit error stops a request. Mention quota to the user only after one.

When a worker stops on a usage-limit error, leave it where it is and do not move the
work to another model family. Tell the user which role is blocked and the reset time
the error gave. After the reset, continue the same worker. A calling workflow's own
fallback for a seat that cannot run still applies. Only a person redeems a reset
credit. Never redeem one or call a redemption endpoint. When you compact, write which
roles are blocked, until when, and which work is urgent into the handoff note.
