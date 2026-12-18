# mail

A [bb](https://getbb.app) plugin that cuts turns agents spend on messages
from other agents. It does three things:

- It removes bb notices that only start a turn to say nothing new.
- `bb mail send` steers a message into a working recipient's turn. For an
  idle recipient the sender chooses whether it starts a turn now or waits in
  the inbox until the next one.
- `bb mail send --where` sends one message to every thread a selector
  matches.

```sh
bb mail send thr_abc --message "main moved to 3d34cff. Rebase before you push."
bb mail send thr_abc --wake --message "Stop: the schema changed. Read docs/schema.md."
bb mail send --where parent=thr_lead --where role=reviewer --message "Review the new diff."
bb mail who --where project=proj_web provider=claudex
bb mail tag add thr_abc role=reviewer
```

## Install

From this repository:

```sh
cd bb-plugins/mail
npm ci --ignore-scripts
bb plugin install . --yes
```

## Commands

| Command | Does |
| --- | --- |
| `bb mail send <thread> --message <text>` | Steers the message into the thread's running turn, or puts it in the inbox of an idle thread |
| `bb mail send <thread> --wake --message <text>` | The same, and starts an idle thread's turn now |
| `bb mail send --where <selector> --message <text>` | Sends the message to every thread the selector matches |
| `bb mail who --where <selector>` | Lists the threads a selector matches, without sending |
| `bb mail tag add <thread> <tag>...` | Adds tags to any thread |
| `bb mail tag rm <thread> <tag>...` | Removes tags |
| `bb mail tag ls [thread]` | Lists a thread's tags, by default the caller's |

`--message-file <path>` reads the message from a file on the caller's
machine instead. `--json` prints a machine-readable report. A message sent
from an agent thread shows `[bb message from thread:<id>]`, as
`bb thread tell` does.

Every message starts with the time it was sent, in the bb server's time zone,
such as `[mail sent 2026-03-05 08:05 +09:00]`, so a recipient that reads it
later knows how old it is.

## Inbox and wake

A message sent to a working thread joins the running turn, with or without
`--wake`, the way `bb thread tell` steers it. Claude Code reads it after the
tool call in progress. ([Mail carries its send time and steers into a working
turn](../../docs/decisions/2026-12-17-mail-carries-send-time-and-steers-into-working-threads.md))

A message sent without `--wake` to an idle thread does not start a turn. It
waits until the recipient's next turn starts, whatever starts it.

When a message is about to start the recipient's turn, mail holds it for a
moment, appends every held inbox message to it, and lets it go. The agent
gets them all in the turn's first prompt, each under its own
`[bb message from thread:<id>]` line. In the timeline they show inside that
message. A bb notice, such as a child finishing, cannot carry the inbox,
because bb refuses edits to its notices. When a notice starts the turn, the
inbox messages join the running turn instead, and Claude Code shows them only
after the turn's next tool call.

### Self-compaction

Held inbox messages count in `queuedMessageCount`, but the self-compact helper
does not treat them as queued work, so they do not stop a compaction. A message
that joins the turn after the helper's `prepare` step is new work to the
helper, so it stops that compaction. A message that arrives during the compaction turn waits for
the next turn, and the helper puts its resume message ahead of it, so the
resume is the first prompt after compaction and mail follows.

Mail marks an inbox message with a plugin submission when it sends it, and
remembers which queued messages it is holding. That memory lives in the
running plugin. If mail restarts while a message is held, that message can
start a turn when bb next tries to deliver it. Each time a thread starts a
turn, mail asks bb which messages it holds for that thread and lets them
join the turn.

## Selectors

`--where` takes terms, and a thread must match all of them. Repeat `--where`
or put several terms in one value separated by spaces.

| Term | Matches |
| --- | --- |
| `project=<id>` | Threads in the project |
| `parent=<thread>` | Every descendant of the thread. It follows nest's logical parent where nest placed a worker under another thread |
| `env=<id>` | Threads in the environment |
| `branch=<name>` | Threads whose environment is on the branch |
| `provider=<id>` | Threads on the provider, such as `claudex` |
| `status=<status>` | Threads in that status, such as `idle` or `active` |
| `<key>=<value>` or `<word>` | Threads with that tag |

A selector send never reaches an archived thread, a thread that has not sent
its first message (such as a held draft), or the sender. The report lists
skipped drafts and the sender. Archived threads are not listed at all. The
message's first line is `[mail to <selector>, sent <time>]` so each recipient
knows it went to a group.

Tags are free text: `key=value` or a bare word of letters, digits, and
`. _ : / -`. The built-in keys above cannot be tags. Any thread can edit any
thread's tags. A new thread starts with no tags, and `bb nest spawn --tag`
sets them when the thread is created.

## Notices

| bb notice | What mail does |
| --- | --- |
| A thread became or stopped being this thread's child | Deletes it, whoever moved the thread |
| A child finished a turn that ended only to start self-compaction, or bb's compaction turn after it | Deletes it, because the child resumes on its own |
| A child finished, and this thread's `bb thread wait <child>` command already printed the child's reply | Deletes it |
| A child finished a turn whose whole reply is `[no-op]` (after trimming) | Deletes it. A reply that merely contains the marker is delivered |
| A child finished while this thread's `bb thread wait <child>` command is still running | Holds it up to 30 seconds, then decides again |
| A child finished with a reply over 4,000 characters | Replaces bb's truncated quote with one line: the reply's first line, its length, and `bb thread output <child>` |
| Any other child notice, a notice bb merged for several children, and environment directory notices | Leaves it alone |

`bb thread wait` alone prints only a status line, so its notice is still
delivered. Run `bb thread wait <child> --timeout <seconds> && bb thread output <child>`
to get the reply in the same command and let mail drop the notice. A wait that
timed out or failed does not count, and neither does a wait that returned
before the child's latest turn started.

## Limits

- If mail is stopped or crashes, held inbox messages are delivered as ordinary
  messages, and bb's notices arrive unchanged. Every check that throws lets
  the message through.
- If adding the inbox to the first message fails, for example because someone
  edited that message at the same moment, the message starts the turn alone
  and the inbox joins the running turn.
- A completion notice changes in place when bb merges another child's outcome
  into it, and bb emits no event for the merge. Before mail deletes or
  replaces a notice, it reschedules the notice 30 seconds out, conditional on
  the notice being unchanged. bb merges nothing into a rescheduled notice. If
  the notice changed, mail leaves it alone. If mail fails after that, the
  notice arrives when the 30 seconds end.
- When that conditional update fails, mail logs the error and the row's
  current state, reads the row again, and decides once more on its current
  contents. It deletes the row only if the row is still one child's completion
  that the rules drop. A row that bb merged another child into, or that changed
  again during the second decision, is delivered, even when every child in it
  would be dropped alone. A row that is already gone is left alone.
- Mail decides from the child's latest reply and turn. If the child starts
  another turn in the second before mail reads them, mail decides from that
  turn.
- The wait check reads at most the parent's last 100 events, and the
  compaction check reads the child's last 100 events. bb refuses a larger
  read. If the child's latest turn started more than 100 events ago, its
  notice is delivered.
- `parent=` follows nest's metadata. A thread moved with
  `bb thread update --parent-thread` keeps any logical parent nest recorded.

## bb internals and experimental APIs

A bb update can change any of these:

- Experimental plugin APIs: `experimental_hooks.on("message.dispatch")`,
  its `experimental_submission`, `attempt`, and `initiator` fields, and `experimental_hooks.recheck` for
  the inbox,
  `threads.experimental_listPluginMetadata` for tags and nest's logical
  parents, and the `waitHolder` filter of `threads.queue.list`.
- bb's notice rows: the `systemNotice` kinds `ownership-assigned`,
  `ownership-removed`, `ownership-batch`, and `child-completed`, the subject
  shape `{ kind: "thread", threadId, outcomes }`, and that plugins may delete
  and reschedule these rows.
- That bb turns a `mode: "auto"` send to a working thread into a `join-turn`
  dispatch attempt, and queues it until the turn starts when the turn is not up
  yet.
- That a plugin may replace a queued message's input with
  `threads.queuedMessages.update`, that bb refuses this for notice rows, that bb
  sends a queued group as one prompt, and that bb's timeline joins text blocks
  with nothing between them.
- That bb sets `originPluginId` on every message a plugin sends, so mail
  cannot use it to tell an inbox message from a wake message, and that bb
  passes the plugin submission only on a message's first delivery attempt.
- bb's 2-second window for merging child notices, during which mail decides.
- That a held notice is released with a `null` send time, because bb rejects
  a send time that is not in the future.
- bb's 4,000-character quote limit for child replies.
- The `commandExecution` items in thread events, with `command`, `exitCode`,
  and `aggregatedOutput`, which Claude Code and claudex threads both produce.
- The command text `bb thread wait <child>`, and the self-compact helper's
  `bb-compact.mjs run` without `--no-resume`. A launch counts only with exit
  code 0, which Claude Code records when it starts the helper in the
  background. A launch that fails in the foreground records another code.
- The `createdAt` time on thread events, which mail compares between the
  parent's wait and the child's turn.
- That bb compacts in a turn of its own with a `thread/compacted` event.
- That nest stores a worker's logical parent as `logicalParentThreadId` in
  its thread metadata, and that one plugin may write another plugin's thread
  metadata, which `bb nest spawn --tag` uses.

## Development

```sh
npm run typecheck
npm test
```

Tested with bb 0.50.1 and plugin SDK 0.6.132.
