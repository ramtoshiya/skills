# Agents never look for, route to, or design for Codex workers

Relations: extends [Codex routing leaves worker-routing after the GPT subscription ended](2026-12-04-take-codex-routing-out-of-worker-routing.md), which left the choice between deleting the Codex text and keeping it as a reference to the agent. The agent kept a reference file and the owner then found agents still searching for Codex. The reference file is deleted.

## Owner's words

"codex는 안 쓴지 한참 됐는데 왜 자꾸 찾습니까?" (2026-12-19, time not recorded, quoted in the brief of the bb thread that corrected this)

## Situation

A coordinator ran `newest-model terra codex` and `newest-model sol codex`, which exited with "the codex catalog lists no terra model" and "no sol model". It ran quota checks with Codex eligible and wrote a worker brief that required a design reaching "Codex and claudex workers", which ruled out Claude Code hooks. The skill text it followed came from a copy of `worker-routing` made on 2026-11-24, before the Codex routing left the repository.

## Scope

Every skill, script, brief and design in the owner's repositories and agent profiles. Workers run on Claude. A design does not have to reach a Codex or `claudex` worker.

## Rules out

- Searching for Codex catalogs, quota or workers, or passing `codex` to a routing script.
- Keeping parked or switched-off Codex routing text where an agent can open it.
- Requiring a new hook, plugin or other mechanism to also work in Codex or `claudex` sessions.
