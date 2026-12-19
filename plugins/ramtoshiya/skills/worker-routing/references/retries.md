# Retries and step-ups {:#retries}

Read this when a worker stopped, failed, or outgrew its row. The rows are in
[Choose the row](../SKILL.md).

A worker that stopped or failed reruns on the same row and side by default. Read its log first with
the tool's `read`, not only its reply. Fix what stopped it, or say in the new brief how to get past
it. A worker stopped by a usage limit moves to another side instead
([Route and quota](../SKILL.md#quota-never-holds-work)).

Step up the whole worker one row only when its work shows the task outgrew its row: a design missing
the requirement, or checks failing while code keeps changing. Say which you saw. Stopping before
either proves nothing about the row. If a `sonnet`-row worker only finds an `opus`-row piece, it
starts that piece on the `opus` row ([Choose the row](../SKILL.md)) instead of stepping up the whole
task. `sonnet` `high` moves to `opus` `high`, and `neon` `medium` moves to `neon` `xhigh` on the
same side. If the top row outgrows its row, split the work or change approach. Never step up to
`fable`. Only urgency does.

After two materially identical failures without progress, change the approach or name the missing
capability.

## Cross-model seats {:#cross-family}

Use a cross-model seat when a calling workflow requires one (such as an arena judge) or a session
judges it needs a second model's view, not after every worker. It runs on the opposite side:
`gemini` for Claude work (including your own Claude session), and `claude` for Gemini work. Never
fill it with the same side.

The check's difficulty picks its row ([Choose the row](../SKILL.md)), not the work's row. Usage
pace does not pick the side. Run the quota script with `--eligible` set to the opposite side alone
to confirm no active limit.

If `route.side` is `null`, the tool cannot start that side, or `newest-model` finds no model, use
the calling workflow's fallback and report why.
