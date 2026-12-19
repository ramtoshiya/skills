# tool-reference

A [bb](https://getbb.app) plugin that supplies bb's half of the
[tool contract](../../docs/tool-contract.md). The `ramtoshiya` plugin's skills
name capabilities such as `spawn` and `compact` instead of bb commands. This
plugin gives every bb thread a `tool-reference` skill that maps each
capability to its bb commands.

- [Workers](skills/tool-reference/references/workers.md) covers `spawn` with
  `bb nest spawn` from the [nest](../nest/README.md) plugin on Claude Code or
  Antigravity, the brief a Gemini worker needs, reading the quota for the
  `worker-routing` skill, waiting for workers, changing a running worker's
  model or moving it to the other provider, and archiving workers.
- [Compaction](skills/tool-reference/references/compact.md) covers `compact`
  for the `self-compact` skill on `claude-code` and `acp-antigravity`. Its
  helper, `scripts/bb-compact.mjs`, waits for the turn to end, runs
  `bb thread compact`, and resumes the thread from the handoff note, as
  [Agent plugins](../../docs/agent-pack.md) describes.

- It sets `TOOL_PARENT_THREAD_ID` in the environment of each Claude Code,
  Claudex, and Antigravity thread that has a parent, so the Hermes learning
  store in [Agent plugins](../../docs/agent-pack.md) treats it as a worker. bb
  names the variable in each thread's `provider.env-resolved` timeline event.

Outside bb nothing loads it, and the skills fall back to the Agent tool and
automatic compaction.

## Install

From this repository:

```sh
bb plugin install bb-plugins/tool-reference --yes
```

The plugin has no package dependencies. `spawn` needs the `nest` plugin, and
`compact` needs Node.js.
