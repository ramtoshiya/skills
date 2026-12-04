# Retries and step-ups {:#retries}

Read this when a worker stopped, failed, or seems to have outgrown its row. The rows are in
[Choose the row](../SKILL.md).

A worker that stopped or failed reruns on the same row by default. Read its thread first, with
`bb thread log <id>` for a BB worker, not only the reply it returned. Fix what stopped it, or say in
the new brief how to get past it. A worker stopped by a usage limit waits for the reset instead,
as [Only a usage limit stops work](../SKILL.md#quota-never-holds-work) describes.

Step up one row only when the worker's own work shows that the task outgrew its row: it produced a
design that misses the requirement, or its checks kept failing while it kept changing the code. Say
which one you saw. A worker that stopped before either happened has shown nothing about its row,
whatever its reason. `sonnet` `high` moves to `opus` `high`.
If `opus` `high` outgrows its row, split the work or change the approach. A step-up never goes to
`fable`. Only urgency does.

After two materially identical failures without progress, change the approach or name the missing
capability.

## Seats outside the Claude family {:#cross-family}

No provider outside the Claude family is available. A seat that the calling workflow requires to be
outside it, such as a cross-model judge, cannot run, so follow the calling workflow's fallback and say
that it was used. Do not fill the seat with a Claude model and call it another family.
