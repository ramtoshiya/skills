# Tool contract

A tool is an interface that runs agent CLIs, such as bb. A skill
that needs a tool names a capability from the table below, and each tool
supplies the commands for it.

## How a tool plugs in

A tool supplies a skill named `tool-reference` that loads only in its own
sessions. The skill maps each capability the tool has to its commands. A
session without that skill has no tool, and the skills that need one fall
back to what the agent CLI does by itself: the Agent tool for workers and
automatic compaction.

A tool that starts a session as another session's worker sets
`TOOL_PARENT_THREAD_ID` in that session's environment to the id of the session
that started it. The Hermes learning store reads it to decide whether the
session records lessons or only proposes them.

`npm test` fails when a file under `plugins/` or `setup/agents/preferences.md`
names a tool.

## Capabilities

| Capability | Meaning | bb |
| --- | --- | --- |
| `spawn` | Start a worker as my child that reports to me when its turn ends, with provider, model, effort, and environment | `bb nest spawn` |
| `tell` | Send a message to another thread and wake it | `bb thread tell`, `bb mail send --wake` |
| `post` | Leave a message in a thread's inbox without waking it | `bb mail send` |
| `read` | Read a thread's last reply or its log | `bb thread output`, `bb thread log` |
| `wait` | Wait for a thread that does not report to me | `bb thread wait` |
| `close` | Archive, stop, or retitle a thread | `bb thread archive`, `stop`, `update` |
| `draft` | Create a thread whose first message waits for a person | `bb draft create` |
| `compact` | Compact this session now | `bb thread compact` |
| `secret` | Get a value from a person into a file | `bb secret request` |
| `identity` | My thread, project, and environment ids | `BB_THREAD_ID`, `BB_PROJECT_ID`, `BB_ENVIRONMENT_ID` |
| `show` | Display a visual inside the chat | The inline-vis directive |

## References

| Tool | Reference | Install |
| --- | --- | --- |
| bb | [tool-reference bb plugin](../bb-plugins/tool-reference/README.md) | `bb plugin install` |
| ramtoshiya-code | `plugin/skills/tool-reference/SKILL.md` in `~/workspaces/ramtoshiya-code`. It has `spawn`, `tell`, `post`, `read`, `wait`, `close`, `draft`, `compact` and `identity`, and not yet `secret` or `show` | None. Control loads it into each session it starts |
