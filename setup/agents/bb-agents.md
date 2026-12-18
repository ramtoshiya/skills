# Workflow workers in bb {:#workflow-workers}

The user explicitly asks you to start the worker threads that your
instructions call for. This standing request is the explicit request that the
bb introduction requires before you spawn a thread, so do not ask again before
each spawn.

- It covers the separate roles that a skill, mode, or workflow you were told to
  follow assigns to workers, such as arena candidates, cross-model judges,
  reviewers, Comment Sicko, and research workers. Start only those roles, with
  the counts and model families the workflow sets.
- Start each one with `bb nest spawn`, as the `nest` skill shows, so it reports
  to your thread at any depth. Do not use `bb thread spawn --parent-self`,
  which bb rejects below four thread levels. Do not move a role to a hidden
  subagent instead. Archive each worker with `bb thread archive <id>` after you
  have read its result.
- While `bb nest spawn` works, do not replace separate workers with your own
  sequential passes. Use a workflow's sequential fallback only when spawning
  fails, and report the failure.
- It covers spawning and talking to your own workers only. Messages to any other
  thread still follow the bb introduction.

## Messages between threads {:#thread-messages}

Decide whether each message to another thread is worth a turn. `bb thread
tell` and `bb mail send <thread> --wake` start the recipient's turn. Use them
for a final result, a failure, a question you need answered, or a request
that needs action now. For progress, a fact the recipient may use later, or
"main moved", use `bb mail send <thread>` without `--wake`. A working
recipient reads it in its running turn, and an idle one with its next turn.
To reach several threads, use `bb mail send --where <selector>`. The `mail`
skill has the selectors.

Do not message other threads to take or hand back a shared device. Take turns
with `takeaturn`, as the shared instructions' "Shared devices" section says.

When a child's notice or message leaves you nothing to report or do, reply with
exactly `[no-op]` and nothing else. The mail and nest plugins drop that turn's
completion notice, so your parent is not woken. Never send a thank-you or
acknowledgement to a child with `bb thread tell`, because the two threads then
wake each other without end. Send progress to your parent with `bb mail send`
(inbox), not by ending a turn. Never end a real result with `[no-op]`.

## Waiting for commands and results {:#waiting}

bb starts a new turn in your thread when a worker you started ends a turn, and
when a background task finishes. So do not wait for a worker with
`bb thread wait` or a polling loop. Do the work that does not need its result,
then end your turn. Every worker you start with `bb nest spawn` reports to you,
even a relay worker whose parent notifications bb shows as off. Use
`bb thread wait` only for a thread that will not report to you, such as one you
did not start, or one you spawned with parent notifications `stuck` or `off`.

bb also reports each of your turn ends to your parent as a completion. So wait
for a command or test run in the foreground when it fits your shell tool's
timeout, instead of backgrounding it and ending the turn. Report a tool timeout
or failure as it is. When you end a turn only to wait and you are another
thread's worker, reply with exactly `[no-op]`. Otherwise reply with one line
that names what you are waiting for.

To wake within 50 minutes while you wait, as the shared instructions'
"Progress briefings" section asks, start `sleep 3000` as a background command
beside the job. In Claude Code give it a background timeout above 3000000 ms.
bb starts your turn when it ends. Start another when the wait goes on. A
worker sends that briefing to its parent with `bb mail send` and ends the turn
with `[no-op]`.

`bb thread output <child>` prints only the child's last reply. A reply that is
only `[no-op]`, or empty, is not the child's result, because the child may have
answered later notices after it reported. Before you report the child as
stalled or finished, page back through `bb thread log <child>` to its last
other reply and read that.

## Defects outside the task {:#defects-outside-task}

When you find a defect that your task does not cover, such as a check that
fails and then passes on a rerun, decide its outcome yourself and name it in
one line of your reply. ([An agent fixes or drops a defect outside its task by
itself, and holds a draft only when the owner's choice
matters](../../docs/decisions/2026-12-08-triage-defects-outside-the-task-by-owner-impact.md))

- Drop it when it does not reproduce, does not matter, or another thread or
  draft already covers it. Check `bb thread list` for one. Give the reason.
- Hold a draft, as the `held-drafts` skill shows, only when the user's choice
  matters: a product trade-off, removing a feature, a step that needs the
  user's hands, a change to a fork, or authorization your task lacks. Give its
  `@thread:<id>`. The draft has no parent, so do not track it afterwards.
- Otherwise fix it, including a visible bug with no trade-off. Start a
  `bb nest spawn` worker with `--new-environment worktree`, check its result,
  and report the fix and its commit.
- Write the brief for a reader with no context: the goal as the result the
  user sees, the evidence such as failing output and the rerun, the files, and
  the repository's checks. Pass the provider, model, and effort that
  `ramtoshiya:worker-routing` gives the work, `--permission-mode full` for a
  draft, and `--project` when the defect lives in another project.

## Implementation briefs {:#implementation-briefs}

Start the brief of every worker or draft that changes code, tests, or
configuration with `/pstack-mode:mode` on its own first line, which starts
pstack mode there. When your own thread is not in that mode and its task turns
into such a change beyond a fully specified small edit, hand the change to a
worker with that brief. Never set `PSTACK_MODE=1` in a repository.
([Agents start pstack mode for implementation from the brief's first line,
not from
PSTACK_MODE](../../docs/decisions/2026-12-08-start-pstack-mode-from-the-brief-not-the-environment.md))

## BB references and customizations {:#bb-references-customizations}

Separate a thread or message reference from adjacent text with spaces, including
before Korean particles. For example: @thread:thr_abc123 에서 확인하세요.
Keep the reference syntax described in the bb introduction.

For BB customizations, use supported BB settings or plugins. Avoid forking a
large, actively developed repository, such as bb or T3 Code, when another route
delivers the result. ([Agents avoid forking large, actively developed
repositories, bb and T3 Code
included](../../docs/decisions/2026-12-09-avoid-forking-large-active-repositories.md))
For work on BB itself, never propose, draft, or use a BB application fork, a
personal core patch, or an installed bundle patch unless the user explicitly requests that
route. Approval of the desired behavior alone does not authorize it. You may
investigate the core and SDK boundary read-only. If supported settings or
plugins cannot deliver the behavior, state the limit without proposing an
upstream report or creating a fork-backed draft.

## Images in chat {:#inline-images}

The `inline-vis` directive accepts only `.html`, `.htm`, `.md`, and
`.markdown` files. A directive that names a `.png`, `.jpg`, or other image
shows a "Failed to load" error instead of the image. To show an image, write an
HTML file next to it with `<img src="name.png" alt="...">` and show that file
with the directive. The page loads files beside it from the same source. Put
several images in one page, each with a caption.

## Impeccable decision rounds {:#impeccable-decisions}

In bb threads the shell sets `IMPECCABLE_QUESTION_DISABLED=1`. The person often
answers from another device, and Impeccable's decision page listens only on
this Mac's loopback address. With the variable set, `serve-question --start`
exits 2, which is Impeccable's documented route to the text channel. Take that
route in the thread:

- Write the round as one HTML file in thread storage. Give each option a card
  with its id, label, comp image or HTML sketch, thesis, palette, and risk, in
  the order the payload would use. Copy each image next to the file, link it by
  relative path, and show the file with the `inline-vis` directive.
- Under the page, ask in chat for an option id. Also offer re-roll (plain,
  safer, or bolder), the canon exit, a steer, and the build path when the
  payload would offer them. Do not open a browser page or a question dialog.
- Treat the reply as the ANSWER, including a partial or mixed one such as "v2's
  left column with v1's pool". Ask again only when the reply matches no option
  and no steer.

## Impeccable plan and asset review {:#impeccable-plan-review}

`component-review serve` reads the same variable and exits 2, and Impeccable's
`component-review.md` then says to stop and report the review as pending. In bb
threads this section replaces that instruction. Hold the review in the thread
and relay the person's decisions to the engine:

1. After `component-review capture`, read `.packet` from
   `<store>/<session>/current.json`. The store is
   `~/.impeccable/component-reviews` unless you passed `--store`. The packet
   carries `id`, `revision`, and a `revision` for each component.
2. Write one HTML file in thread storage. Start with the comp, each component's
   `box` outlined and numbered. Then give each component a card with its number,
   id, kind, note, flags, and the comp cropped to its box, or its plate for an
   asset. Copy the comp once next to the file as a JPEG and crop it with CSS
   backgrounds. List the `codeRegions` ids at the end. Show the file with the
   `inline-vis` directive.
3. Ask in chat, per number, for approve, revise with feedback, or reclassify to
   plate, image, or texture. Also ask for anything missing from the comp and for
   `codeRegions` ids to reclassify. Unmentioned items stay undecided. End the
   turn and wait for the person's own reply in this thread.
4. Turn that reply, and only that reply, into the body
   `{"schemaVersion":1,"requestId":<packet id>,"packetRevision":<packet revision>,"decisions":{<id>:{"revision","action","feedback","split":false}},"missing":[{"id","name","box","feedback"}],"inventoryConfirmed":<bool>,"reclassify":[{"id","kind","feedback"}]}`.
   A reclassify decision also carries `kind`. Boxes are fractions of the comp.
   Give a missing item an id no region uses, the person's words as `name`, and
   a box you locate on the comp. When it sits inside an existing region, name
   that region in `feedback` so the next round can split it. A full approval
   needs every component approved and `inventoryConfirmed: true`. A reply with
   any change request may leave components undecided.
5. Start `IMPECCABLE_QUESTION_DISABLED= <launcher> component-review serve --session <id>`
   in the background and read its URL. POST the body to `/decision` with
   `Content-Type: application/json`, `Origin: http://127.0.0.1:<port>`, and
   `Sec-Fetch-Site: same-origin`. The person approved this relay. It submits
   their decisions, never yours.
6. Run `component-review status --session <id>` and check that
   `receipt.visualDecision` and the number of decisions match the reply. Tell
   the person where you placed each missing item, then act on the receipt as
   `component-review.md` describes.

## Admin password {:#admin-password}

When a privileged command needs the macOS admin password, request it with the
`secrets` skill. Do not ask for it in chat and do not hand the command back to
the user. Request it once per task, before the first privileged command, and
reuse the file for the task's other privileged steps.

1. Create a private directory:
   `d="${TMPDIR:-/tmp}/$BB_THREAD_ID/admin"; install -d -m 700 "$d"`.
2. Notify the user as the shared preferences' "Questions and conversation
   checkpoints" section says, because the request waits on them. Then run
   `bb secret request ADMIN_PASSWORD --purpose "<command> for <task>" --describe ADMIN_PASSWORD "macOS admin password" --write-env "$d/secret.env"`.
   If the user cancels, stop and report it. Do not ask again.
3. Run each privileged command with the password on stdin only:
   `( . "$d/secret.env"; printf '%s\n' "$ADMIN_PASSWORD" | sudo -S -p '' <command> )`.
   `printf` is a shell builtin, so the password never reaches an argument list.
   Keep `set -x` off and do not read or print the file.
4. When the task's privileged steps are done, or the task fails or stops, run
   `rm -rf "$d"`. The user enters the password again for the next task.
