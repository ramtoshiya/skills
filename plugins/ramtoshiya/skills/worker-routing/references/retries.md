# Retries and step-ups {:#retries}

Read this when a worker stopped, failed, or seems to have outgrown its row. The rows are in
[Choose the row](../SKILL.md).

A worker that stopped or failed reruns on the same row and side by default. Read its log first with
the tool's `read`, not only the reply it returned. Fix what stopped it, or say in the new brief how to
get past it. A worker stopped by a usage limit moves to another side instead,
as [Route and quota](../SKILL.md#quota-never-holds-work) describes.

Step up one row only when the worker's own work shows that the task outgrew its row: it produced a
design that misses the requirement, or its checks kept failing while it kept changing the code. Say
which one you saw. A worker that stopped before either happened has shown nothing about its row,
whatever its reason. `sonnet` `high` moves to `opus` `high`, and `neon` `medium` moves to `neon`
`xhigh` on the same side.
If the top row outgrows its row, split the work or change the approach. A step-up never goes to
`fable`. Only urgency does.

After two materially identical failures without progress, change the approach or name the missing
capability.

## Cross-model seats {:#cross-family}

When the calling workflow needs a seat outside the model family that produced the work, such as a
cross-model judge or reviewer, the seat runs on the opposite side: `gemini` for work that Claude
produced, including your own session's work when you run on Claude, and `claude` for work that
Gemini produced. Never fill the seat with the same side.

The check's own difficulty picks the row on that side by [Choose the row](../SKILL.md), not the
row of the work it checks. Usage pace does not choose the side. Run the quota script with
`--eligible` set to the opposite side alone, which confirms that side has no active limit.

When `route.side` is `null`, when the tool cannot start a worker on that side, or when
`newest-model` finds no model for it, the seat cannot run. Follow the calling workflow's fallback
and say in the report that it was used and why.
