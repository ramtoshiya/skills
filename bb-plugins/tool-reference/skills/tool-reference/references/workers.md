# Workers {:#workers}

Read this before your first worker thread. The `worker-routing` skill decides the row, side, and
urgency. This file covers the commands. `<routing-dir>` is that skill's directory.

## Start a worker {:#start}

Start each worker with `bb nest spawn` from the bb `nest` plugin. Run this as one shell command:

```sh
read -r -d '' brief <<'BRIEF'
<brief>
BRIEF
bb nest spawn --project "$BB_PROJECT_ID" --title "<role>" \
  --provider claude-code --model "$(<routing-dir>/scripts/newest-model <family>)" \
  --reasoning-level <effort> \
  --environment "$BB_ENVIRONMENT_ID" --prompt "$brief"
```

For a worker on the `gemini` side, pass the Antigravity provider and pipe its catalog into
`newest-model`:

```sh
model=$(bb provider models acp-antigravity --json | <routing-dir>/scripts/newest-model <family>) &&
bb nest spawn --project "$BB_PROJECT_ID" --title "<role>" \
  --provider acp-antigravity --model "$model" --reasoning-level <effort> \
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

- `--provider` is `claude-code` for the `claude` side and `acp-antigravity` for the `gemini` side.
- `--model` is the output of `newest-model`, as the `worker-routing` skill requires. If the script
  exits nonzero, do not start the worker with an empty `--model`.
- `--reasoning-level` is the row's effort. Confirm that `bb provider models <provider> --json` lists
  it in the model's `supportedReasoningEfforts`. BB drops a level the model does not list, and the
  worker then runs at its own default.
- `--environment "$BB_ENVIRONMENT_ID"` shares your checkout, including uncommitted changes. Use it
  for read-only roles and for workers whose files no other writer touches at the same time. When
  workers edit overlapping files in parallel, or the calling workflow asks for isolation, commit
  what they need and pass `--new-environment worktree --base-branch "$(git branch --show-current)"`
  instead. Merge such a worker's commits into your branch before you archive it. Always pass one of
  these flags. Without one, the worker gets a fresh worktree of the project's default branch, which
  has neither your branch nor your uncommitted changes.

A `gemini` worker runs in Antigravity. Antigravity runs in `Accept edits` mode automatically. It
sees the ramtoshiya plugin's skills, the user's preferences, and bb's instructions, but a first
line such as `/pstack-mode:mode` reaches it as plain text, not as a command. Give its brief the
absolute paths of every file a command would have loaded, such as pstack mode's `mode.md` and
`HOSTS.md`, and tell it to read them first. Also tell it to run `bb status` and read its
`Parent` line, so it knows which thread it reports to.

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

## Read the quota {:#quota}

Read the `claude` side through the Provider usage plugin's read-only RPC, which runs collection on
the selected machine rather than inside your command sandbox. Use `thread.environment.hostId` from
`bb status --json` as `<machine-id>`, and do not print the lookup output, because it names the
account:

```sh
usage=$(bb plugin rpc call bb--provider-usage getUsage --input-file /dev/stdin --json <<'JSON'
{"force":false,"machineIds":["<machine-id>"],"providerIds":["claude-code"],"maxAgeMs":300000}
JSON
)
printf '%s' "$usage" | uv run --no-project --managed-python --python '>=3.11' python \
  <routing-dir>/scripts/quota-pace.py --eligible <sides>
```

The script reads the RPC's `Weekly limit` window for `claude-code`. When the RPC fails or lacks that
window, the script asks `quotio-cli` instead. The RPC can be callable even when
`bb plugin rpc list` does not advertise it. Do not enable or install a plugin just for this lookup.
The script reads the `gemini` side itself with `agy usage --json`.

## Change a running worker's model {:#move}

A thread keeps its provider. To change a running worker's model on the same side, such as from
`opus` to `fable`, stop the running turn, set the model, and tell it to continue:

```sh
bb thread stop <id>
bb thread update <id> --model "$(<routing-dir>/scripts/newest-model fable)"
bb thread tell <id> 'Continue the task on the new model.'
```

When urgency ends, the new model can wait for the next turn, so skip the stop and the
continue message and run only `bb thread update <id> --model <model>`.

To move a worker to the other side, such as a Gemini worker whose work became urgent or a worker
stopped by a usage limit, hand it off:

1. `bb thread stop <old-id>`. Leave the old thread idle and do not archive it yet.
2. Read where it stands: `bb thread log <old-id>`, and `git status` and `git diff` in its
   environment.
3. Start the new worker with `bb nest spawn` as above, on the target side's provider, with
   `--environment <old worker's environment id>` so it sees the same files. Its brief carries the
   original brief, the state reached, the uncommitted changes it now owns, and what is left.
4. Move the old worker's children under the new one. List them with
   `bb nest list --parent <old-id> --json`. Run `bb thread update <child-id> --parent-thread <new-id>`
   for each row whose `route` is `child`. A `relay` row cannot move. It keeps reporting to the old
   worker, so read its result with `bb thread output <child-id>` and pass it to the new worker.
5. Archive the old worker after the new one finishes. Archiving a thread also archives the children
   still under it and its relay workers, so step 4 comes first.

## Archive workers {:#archive}

Archive each worker with `bb thread archive <id>` once you have read its reply, merged its commits,
and need nothing more from it. Archiving keeps the worker's history, removes it from the thread
list, and archives the workers it started. A worker in your environment leaves that environment in
place. A worktree worker's checkout is removed five minutes after archiving, and its branch stays.
