---
name: tool-reference
description: >-
  bb's commands for the capabilities that tool-neutral skills name: spawn,
  tell, post, read, wait, close, draft, compact, secret, identity, and show.
  Read it when a skill sends you to the tool's reference.
---

# bb tool reference

| Capability | bb |
| --- | --- |
| `spawn` | `bb nest spawn`, as [Workers](references/workers.md) describes |
| `tell` | `bb thread tell <id>`, or `bb mail send <id> --wake` as the `mail` skill describes |
| `post` | `bb mail send <id>` |
| `read` | `bb thread output <id>` for the last reply, `bb thread log <id>` for the log |
| `wait` | `bb thread wait <id>`, only for a thread that does not report to you |
| `close` | `bb thread archive <id>`, `bb thread stop <id>`, `bb thread update <id>` |
| `draft` | `bb draft create`, as the `held-drafts` skill describes |
| `compact` | [Compaction](references/compact.md) |
| `secret` | `bb secret request`, as the `secrets` skill describes |
| `identity` | `BB_THREAD_ID`, `BB_PROJECT_ID`, and `BB_ENVIRONMENT_ID` |
| `show` | The inline-vis directive, as the `inline-vis` skill describes |
