# Compaction {:#compact}

Use the bundled helper after you write the handoff note that the `self-compact` skill describes.
It requires `node` and the installed `bb` CLI, and supports BB's `claude-code` and
`acp-antigravity` providers. On `acp-antigravity`, the `customAgents` entry in `provider-acp`
must set `supportsManualCompaction: true` or `bb thread compact` refuses the request. It does
not install dependencies or change BB settings. Other providers use the `self-compact` skill's
automatic-compaction fallback.

Give this helper exclusive control of the thread until it finishes. Do not launch another helper
or send more prompts to this thread during that time. Other threads can keep working.

First, prepare in a standalone foreground Bash call. Use this skill's actual directory for
`<skill-directory>` and the absolute handoff note path:

```sh
node "<skill-directory>/scripts/bb-compact.mjs" prepare "<handoff-note>"
```

Preparation checks the thread and note and returns `launchSeq` and `turnId`. It allows earlier
requests only if BB recorded their acceptance into this turn before the preparation command
started. It also allows this turn's automatic compactions that BB recorded before that command.
Do not wrap the command in a way that hides it from the BB log.

Pass `launchSeq` and `turnId` to the background command so it can recognize this turn even if it
starts after you stop:

```sh
node "<skill-directory>/scripts/bb-compact.mjs" run "<handoff-note>" --launch-seq <launchSeq> --turn-id <turnId>
```

Launch the second command in the background and end the turn immediately with one line saying
compaction is scheduled and work will resume. Do not wait for the helper in the foreground. It is
waiting for this turn to end.

- On `claude-code`, use Bash with `run_in_background: true`, `timeout: 600000`, and completion
  notifications. The Bash timeout must exceed the helper's five-minute deadline.
- On `acp-antigravity`, use `run_command` with `WaitMsBeforeAsync: 500` and `IsDaemon: true`. A
  non-daemon background command holds `turn/completed` open in `agy acp` and deadlocks the helper.
  `IsDaemon: true` lets the turn complete immediately, keeps the helper running across turn end,
  and delivers a wakeup message with the exit code and output if the helper exits non-zero.

If the next step needs the user's answer, add `--no-resume` and end with the question.
Use the automatic-compaction fallback if the shell cannot report background failures.

The helper targets only `BB_THREAD_ID`. It waits for the invoking turn to finish successfully,
then requests compaction with `bb thread compact`. It links the new structured compact request
to its accepted turn and requires both `thread/compacted` and a successful `turn/completed`
for that turn. A command receipt, a closed `contextCompaction` item, or an assistant summary
does not prove compaction. It queues the handoff instruction with `tell --mode queue` once BB has
accepted the compact request, and moves it ahead of every queued message except the ones the mail
plugin holds. BB starts the turn after compaction from the first queued message, so a message that
queued during compaction, such as mail or a child notice, would otherwise start that turn and the
resume would wait behind it.

A `bb` call that only reads, such as `thread show`, `thread log`, `thread interactions list`,
and `thread queue list`, is tried again when one attempt outlasts its timeout, which starts at
15 seconds and doubles on each retry, until the helper's five-minute deadline. On a heavily loaded
Mac a single call can take longer than 15 seconds. A call that sends or changes something, such as
`thread compact` or `thread tell`, is never repeated. When a call fails, the error names the
command and either how long it ran before timing out or its exit code and stderr.

Pending interactions, queued work before the request (messages that the mail plugin holds in the
inbox do not count), another request, missing proof, or failure
stop the helper and keep the note. When the proof fails, the helper deletes the resume it queued.
Messages that queue while compaction runs do not fail a proven compaction. Read the background
error before deciding how to continue. Do not retry a send automatically, because its delivery can
be uncertain. If the first turn after compaction did not start from the resume, the helper fails
with the resume's queue id. The resume is still queued and follows that turn, so read the note
first. With `--no-resume`, a completion notification does not authorize continuing past the
user's pending question.
