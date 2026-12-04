# BB workers {:#bb-workers}

Read this before your first worker thread. [Worker routing](../SKILL.md) decides the row
and urgency. This file covers the commands.

## Start a worker {:#start}

Start each worker with `bb nest spawn` from the bb `nest` plugin. Run this as one shell command:

```sh
read -r -d '' brief <<'BRIEF'
<brief>
BRIEF
bb nest spawn --project "$BB_PROJECT_ID" --title "<role>" \
  --provider claude-code --model "$(<skill-dir>/scripts/newest-model <family>)" \
  --reasoning-level <effort> \
  --environment "$BB_ENVIRONMENT_ID" --prompt "$brief"
```

`bb nest spawn` makes the worker a child of your thread, as `bb thread spawn --parent-self` does.
bb rejects that command below four thread levels, and `bb nest spawn` then runs the worker under
the nearest ancestor that can take it and relays its results to you. Do not use
`bb thread spawn --parent-self`. If `bb nest` is missing, say that the bb `nest` plugin is not
installed and stop.

- `read` exits 1 at the end of the heredoc, so do not join it to the next command with `&&`. Keep
  the heredoc out of `$(...)`. `--prompt-file -` fails, because plugin commands cannot read
  multi-line standard input. `--prompt-file <path>` works.

- `--model` is the output of `newest-model`, as the skill's first section requires. If the script
  exits nonzero, do not start the worker with an empty `--model`.
- `--reasoning-level` is the row's effort. Confirm that `bb provider models claude-code --json` lists
  it in the model's `supportedReasoningEfforts`. BB drops a level the model does not list, and the
  worker then runs at its own default.
- `--environment "$BB_ENVIRONMENT_ID"` shares your checkout, including uncommitted changes. Use it
  for read-only roles and for workers whose files no other writer touches at the same time. When
  workers edit overlapping files in parallel, or the calling workflow asks for isolation, commit
  what they need and pass `--new-environment worktree --base-branch "$(git branch --show-current)"`
  instead. Merge such a worker's commits into your branch before you archive it. Always pass one of
  these flags. Without one, the worker gets a fresh worktree of the project's default branch, which
  has neither your branch nor your uncommitted changes.

If the newest-model guard plugin rejects the spawn, it fails with HTTP 409 and names the newest ID,
and no thread is created. Spawn again with the script's output.

BB has no read-only permission mode, and a worker inherits your permission mode. For a read-only
role, name the protected targets in its brief. Tell it not to change the checkout or commit.
After it finishes, run `git status` to confirm that the checkout did not change.

## Wait for workers {:#wait}

Do not wait for a worker with `bb thread wait`. Do the other work you have, then end your turn. The
worker's result starts a new turn. The bb instructions' "Waiting for commands and results" section
says what to reply when you end a turn to wait. For a worker that the nest command placed past the
depth limit, the result arrives as a message that starts with `[nest] Automatic report from your
worker` and needs no reply.

The messages that bb and nest send quote a final reply of up to 4,000 characters. A longer reply
arrives as one line with its first line and length, and `bb thread output <worker-id>` prints it
whole. When that output is only `[no-op]` or empty, read `bb thread log <worker-id>` back to the
worker's last other reply before you call it stalled or finished.

## Change a running worker's model {:#move}

To change a running worker's model, such as from `opus` to `fable`, stop the running turn, set the
model, and tell it to continue:

```sh
bb thread stop <id>
bb thread update <id> --model "$(<skill-dir>/scripts/newest-model fable)"
bb thread tell <id> 'Continue the task on the new model.'
```

When urgency ends, the new model can wait for the next turn, so skip the stop and the
continue message and run only `bb thread update <id> --model <model>`.

## Gate fixer {:#gate-fixer}

When a failed shared gate is urgent, one session starts one fixer:

- If a worker already fixes the gate, the session that started it switches it.
- If none exists and your session has a parent, tell the parent with `bb thread tell` and do not
  spawn one.
- If none exists and your session is top-level, the first session that notices spawns the fixer
  and tells the other affected top-level sessions with `bb thread tell` that it has taken
  the fix. Sessions told so do not spawn their own.

## Archive workers {:#archive}

Archive each worker with `bb thread archive <id>` once you have read its reply, merged its commits,
and need nothing more from it. Archiving keeps the worker's history, removes it from the thread
list, and archives the workers it started. A worker in your environment leaves that environment in
place. A worktree worker's checkout is removed five minutes after archiving, and its branch stays.
