# Hooks

The plugins add ten Claude Code hooks, seven in `ramtoshiya` and three in
`ramtoshiya-cc`. The `ramtoshiya` plugin also ships a Git hygiene check that is not
registered, so no agent runs it. The package and Python guard and the commit
attribution guard also run in [Google Antigravity](https://antigravity.google/),
which also gets a session start hook that injects the shared preferences.

| Hook | Runs | Plugin |
| --- | --- | --- |
| Package and Python guard | Before each shell command | `ramtoshiya` |
| Commit attribution guard | Before each shell command | `ramtoshiya` |
| Python module hint | After each shell command | `ramtoshiya` |
| Instruction prose hint | After each file edit or write | `ramtoshiya` |
| UI lens before-step note | After each file edit or write | `ramtoshiya` |
| UI lens review hold | When a session would stop | `ramtoshiya` |
| UI lens landing gate | Before each shell command | `ramtoshiya` |
| Context budget | After each tool call, on each prompt, and after a compaction | `ramtoshiya-cc` |
| Hermes memory snapshot | When a session starts, is cleared, or compacts | `ramtoshiya-cc` |
| Hermes skill usage | After each Skill tool call | `ramtoshiya-cc` |

Claude Code runs the hooks through `hooks/hooks.json`. The package and
Python guard, the commit attribution guard, the Python module hint, the
instruction prose hint, and the context budget are the `guard`,
`commit-trailer`, `module-hint`, `prose-hint`, and `context-budget`
subcommands of one Go program, `ramtoshiya-hooks`, which
Claude Code runs directly. It is built from the Go source in
`plugins/ramtoshiya/hooks` into the `hooks` directory of both plugins, and Git
does not track it. [Machine setup](setup.md) describes the build. A running
session keeps the hook commands it read when it started, so
`python-module-hint.py` and `ramtoshiya-cc/hooks/context-budget.py` stay at
their earlier paths and hand each call to the same subcommands. The Hermes
learning hooks, the UI lens hooks, and the Git hygiene check are Python scripts
that use only the standard library, and each runs as:

```sh
uv run --offline --no-project --managed-python --python '>=3.11' --no-config --exclude-newer '3 days' python <hook>
```

The three UI lens hooks are the `hook` subcommands of the `ui-lenses` skill's
script. The note after an edit names the before-step for each UI pattern the
edit adds, once per session. The hold blocks a session from stopping while the
UI files it changed need a lens whose review record in `.ui-lenses/reviews/` is
missing or unresolved. It lets a session stop while a review is recorded as
pending, and the second stop after a block. The gate refuses a shell command
that a repository's `.ui-lenses/config.json` names in `gate` until the branch's
records are committed and resolved. It matches each simple command's command
word and unquoted arguments, and the bodies of `bash -c`, `eval` and command
substitutions, but not quoted arguments, heredoc bodies or comments. The skill describes the lenses, the record,
and the config. The hooks run the reviews without anyone asking for them, and
their findings block finishing and landing, as [Agents run UI lens reviews on
every web UI change without being asked, and findings block
finishing](decisions/2026-12-19-agents-run-ui-lens-reviews-without-being-asked.md)
records.

None of the hooks is a sandbox. They read command text and never execute it, so
a dynamic script, an alias, or a deliberate workaround gets past them.

The commit attribution guard's size limits are soft. It reads message files up
to 1 GiB, and a message file above 1 MiB is still used. Each such case adds a
line with the limit name, the byte count, and the soft limit to
`$XDG_STATE_HOME/ramtoshiya/size-warnings.log`, or
`~/.local/state/ramtoshiya/size-warnings.log`. Claude Code does not keep hook
stderr, so the warnings go to this log. A message file above 1 GiB is logged and
not checked.

## Antigravity

Antigravity loads `ramtoshiya` through
`plugins/ramtoshiya/.antigravity-plugin/plugin.json` and reads hooks only from
`plugins/ramtoshiya/hooks.json`. Claude Code reads `hooks/hooks.json` and
ignores that file. The Antigravity file registers two hooks before each
`run_command` tool call:

```sh
./hooks/ramtoshiya-hooks antigravity guard
./hooks/ramtoshiya-hooks antigravity commit-trailer
```

It also registers one `SessionStart` hook, which the Session start section
below describes.

The paths are relative because Antigravity starts a hook in the plugin
directory. Both commands run the same rules as in Claude Code and give the same
reasons. The program translates only the input and the answer:

| The hook needs | Antigravity sends |
| --- | --- |
| The shell command | `toolCall.args.CommandLine` |
| The directory of the command | `toolCall.args.Cwd`, or `cwd` when that is missing or empty |

A conversation without a workspace has an empty `cwd`. The hooks then use the
home directory to find settings and relative paths. The answer is
`{"decision":"allow"}` or `{"decision":"deny","reason":"..."}`. An allowed
command still goes through Antigravity's other hooks and permission rules.

When the program cannot read the input, including a `run_command` call without
a command, the package and Python guard denies the command and the commit
attribution guard allows it. When a hook process exits with an error,
Antigravity runs the command. Only `run_command` calls are checked.

### Session start

```sh
./hooks/ramtoshiya-hooks antigravity session-start
```

The hook gives each new session the owner's shared preferences. Antigravity
truncates every rule file at 24,000 bytes, so `~/.gemini/GEMINI.md` would lose
the end of the preferences. The hook reads `~/.claude/CLAUDE.md` under the home
directory of the process and prints

```json
{"injectSteps":[{"systemMessage":{"systemMessage":"<file text>"}}]}
```

Antigravity adds that text to the session as a system message. Bytes that are
not valid UTF-8 become U+FFFD. When the file is missing, empty, or unreadable,
the hook prints `{}` and exits 0, and the session starts without the text. The
hook ignores its input. The registration lists the handler directly under
`SessionStart`, without the `hooks` list and `matcher` that `PreToolUse` uses.

The hook injects once per session. Antigravity's own compaction might drop the
text, and a hook that fails to run leaves the session without it.

To check it in a new session, run `agy`, or start a thread in bb with an
Antigravity model, after `mise run agents:sync` has linked the plugin. Ask the
agent to quote the last sentence of `~/.claude/CLAUDE.md`. It can answer only
when the hook ran.

The other hooks do not run in Antigravity:

- The Python module hint, the instruction prose hint, and the context budget
  add context after a tool call. Antigravity's `PostToolUse` hook receives the
  tool call and an error string, not the output of the tool, and its answer
  cannot add context.
- `ramtoshiya-cc` has no Antigravity manifest.

## Package and Python guard

The `guard` subcommand checks shell commands for these rules:

- No global package changes: `npm`/`pnpm` global installs, removals, and
  links, Yarn `global` changes, and `uv tool` installs, upgrades, and
  removals.
- One-shot package runs must pin an exact version: `npx tool@1.2.3`,
  `npm exec --package=tool@1.2.3 -- tool`, `pnpm dlx tool@1.2.3`,
  `yarn dlx tool@1.2.3`, and `uvx tool==1.2.3`. Every package named in the
  command must be pinned, including `--package`, `--from`, and uv's `--with`.
  Tags, ranges, missing versions, URLs, and local paths are rejected.
- Commands that resolve or install packages, including `uv run`, need a
  configured minimum release age of at least three days. Until a setting
  exists, the guard blocks them. [Agent plugins](agent-pack.md) lists the
  settings. The guard also rejects flags, environment variables, config
  values, and exemptions that would allow newer releases. It reads the npm, pnpm, and
  Yarn settings and the uv TOML files that apply to the command, and denies
  settings it cannot parse. A stronger flag does not excuse a weaker value in a
  config file. The package managers enforce the age themselves. The guard only
  checks that the setting is in place.
- Python itself runs normally. `pip`, `pip3`, `python -m pip`,
  `python -m ensurepip`, and `python setup.py install` or `develop` are
  blocked unless they use a virtual environment's executable by path, such as
  `.venv/bin/pip`, because they would install into a system or Homebrew
  Python. `uv pip` with `--break-system-packages` is blocked too. For
  packages, use `uv add`, `uv pip` inside a project, or
  `uv run --with package==1.2.3 python`.

After a `cd` to a variable path such as `cd "$DIR"`, the guard cannot find
project settings or resolve relative paths. Commands that need them, such as
`npm install` or `uv sync`, are denied until a `cd` to a literal absolute path
or the home directory. An absolute directory option such as
`uv --directory /path/to/project sync` also supplies the missing path.
Commands that use only user settings, such as `uvx tool==1.2.3`, and commands
such as `git status` still run.

The same shared guard checks common model commands:

- `hf download` and `huggingface-cli download` require `--revision` with a
  full 40-character commit hash. Branches, tags, short hashes, missing values,
  and conflicting mutable revision declarations are denied. This also applies
  to dataset and space downloads, which can carry model artifacts or code.
- `ollama pull`, `run`, and `create` are denied because these command forms do
  not establish reviewed, immutable artifact provenance. Even a cached `run`
  is denied because it can fetch a missing model.
- oMLX and vLLM `serve`, `mlx_lm.server`, `mlx_vlm.server`, `llama-server`,
  `llama-cli`, and MLX `generate`/`convert` commands require an explicit,
  existing local model path beginning with `/`, `./`, `../`, or `~/`.
  A Hub repository id is not a local path. Servers also require an explicit
  loopback `--host` (`127.0.0.1`, `::1`, or `localhost`).
- Recognized oMLX, vLLM, llama, and MLX commands reject `--trust-remote-code`
  and `--trust_remote_code`, including abbreviated spellings and explicit
  false values. Omit the flag. MLX adapter paths must also be local.
- llama commands reject Hub and URL source flags and the environment settings
  `LLAMA_ARG_HF_REPO`, `LLAMA_ARG_HF_REPO_V`, `LLAMA_ARG_HF_FILE`, and
  `LLAMA_ARG_MODEL_URL` even alongside a local model path. Download through
  the pinned acquisition step instead.

Subcommand help remains available. The guard also recognizes these entry points
through `uv run` and Python `-m`, including attached module arguments. Existing
Python and package-age checks still apply.

A full revision identifies bytes, not a trustworthy publisher or safe behavior.
Before loading, review the publisher and revision, record the source repository,
revision, filenames, and SHA-256 hashes, and verify those hashes after download
and conversion. Prefer non-executable weight formats such as safetensors.
Review tokenizer, configuration, templates, and loader code too. A clean
benchmark does not rule out a trigger-based backdoor in weights.

Run inference in a separate, least-privilege process with only the required
inputs and model files mounted. Remove credentials and project secrets, deny
outbound network access after acquisition, and give the process no shell or
agent tool authority. Treat model output as untrusted data and validate it
before any downstream action. Loopback binding alone does not provide this
isolation. A pinned local model can still produce malicious or incorrect output.

These are command-text checks, not artifact attestation or OS isolation.
They do not fetch metadata, enforce a model release-age floor, hash large
artifacts, inspect model contents, verify local directory provenance, or apply
network/filesystem restrictions. Local files can change after review. Direct
SDK calls, inline scripts, HTTP clients, other loaders, custom wrappers, and
already-running inference services are outside model-rule coverage. Download
and review first, then use a local path with a separately isolated runtime.

The same shared guard checks `pkill` and `pgrep`. On macOS both commands read
every argument after the first pattern as another pattern. So
`pkill -f "load.ts" -U 501` also stops every process whose command line
contains `-U` or `501`, which includes other agent sessions. The guard denies a
`pkill` or `pgrep` command with more than one pattern, including patterns after
`--`. Put the options first and join alternatives into one pattern with `|`.

The guard also denies `pkill` with `-f` or `-x`, alone or inside a cluster such
as `-9f`. Both select by command line or exact name across the whole Mac, and
every session runs as the same user, so a pattern like `tools/check` or `yes`
stops other sessions' processes too. `-U` does not keep sessions apart. Keep the
PID when you start a process (`$!`), then run `kill "$pid"`, or stop its
children with `pkill -P "$pid"`. `pgrep -f` and `pgrep -x` only list processes
and stay allowed. The guard does not check `killall` or a `pkill` pattern given
without `-f` or `-x`. See [pkill by command line or name is denied](decisions/2026-12-06-deny-pkill-by-command-line-or-name.md).

`uv python install` is always allowed.

The guard parses each command with the Bash parser from
[mvdan.cc/sh](https://github.com/mvdan/sh), and with its zsh parser when Bash
rejects the command, because agents on a Mac often run commands in zsh. It
checks every command inside it: sequences, pipelines, subshells, command
substitutions, function bodies, conditions, loops, and `sh -c` and similar
wrappers. A `cd` or a variable assignment counts only inside its own subshell,
substitution, or function body. Quoted text is data. Heredoc bodies are data
too, so a script fed to `bash` on standard input is not checked, but a command
substitution in an unquoted heredoc is.

The parsers are stricter than the shells in two places, so the guard edits the
command where parsing stopped and parses it again. zsh runs an empty command
after `;`, `&`, `&&`, or `||`, as in `server &; echo $!` or a command that ends
in `&&`, so the guard drops that separator. Bash and zsh read
`((cd dir && make) | tee log)` as nested subshells when it is not arithmetic,
so the guard splits the `((`. These edits only remove separators or add a
space, so every command in the text is still checked. A command that neither
parser accepts after these edits is denied with the parser's error and a
request to rewrite it in plain Bash syntax. Wrappers nested more than four deep
are denied as well. A denial reaches the agent as the hook's reason.

When the guard cannot run, Claude Code applies its own rules for a failing
hook process.

## Python module hint

The `module-hint` subcommand reads a shell command's output after it runs,
whether the command succeeded or failed. When the output contains
`ModuleNotFoundError: No module named '<module>'`, it tells the agent to rerun the command as
`uv run --with PACKAGE==VERSION python SCRIPT ARGS`. Agents otherwise tend to
report a script as unrunnable when the system Python lacks one of its
packages, even though uv can supply the package. The hint names the module,
notes that the package name can differ (`pyyaml` provides `yaml`), and points
to `--offline` for versions already in uv's cache. The package and Python
guard still checks the rerun.

Claude Code receives the hint as added context for the `Bash` tool
call. It reports a failed command through `PostToolUseFailure` instead of
`PostToolUse`, so `hooks.json` registers the hint for both events. The hint never blocks a command, and any error adds nothing. Output that only mentions the error, for
example a log being read, also gets the hint.

## Instruction prose hint

The `prose-hint` subcommand runs after the `Edit`, `Write`, and `MultiEdit`
tools. Agents can skip or forget a rule written as prose, and no other check
reviews prose in instruction files, which tend to grow by one rule after each
incident. When an edit adds a line
to an agent instruction file, the hook adds a note to the agent's context that
names the file and tells it to act on each added line:

- Delete the line if code, a type, a lint, a test, or a check already makes it
  hold, or if it only tells an incident, a date, or a measurement.
- If a tool fix, a lint or check whose error names the fix, a type, a test, or
  a shared helper can make the line unnecessary, make that change and delete
  the line.
- Keep a line only for judgement that nothing can check.

An agent instruction file is a file named `AGENTS.md`, `CLAUDE.md`, or
`CLAUDE.local.md` in any directory, or any file under a `.claude/rules/`,
`.claude/skills/`, `.agents/`, or `.cursor/rules/` directory. Other files get no
note, including records under `docs/decisions/` and the skills of a plugin
such as `plugins/*/skills/`.

An edit adds a line when a non-blank line of the new text, ignoring leading
and trailing spaces, is not a line of the text it replaces. `MultiEdit` is
judged the same way over each of its edits, and `Write` counts when the
content has any non-blank line. A deletion, a reordering, and a change of
indentation or blank lines stay silent.

Limits:

- The hook compares lines, not meaning. A reworded line counts as added.
- The hook sees only edits through these three tools. A shell command that
  appends to a file, or a tool of another agent, is not covered.
- It never blocks an edit, and any error adds nothing.

## Git hygiene check

`plugins/ramtoshiya/hooks/git-hygiene-guard.py` is not registered in
`plugins/ramtoshiya/hooks/hooks.json`, so Claude Code does not run it.
It is off to see whether agents leave uncommitted work behind without it. To
turn it on, add this entry under `"hooks"` in that file, then follow the update
steps in [Agent plugins](agent-pack.md).

```json
"Stop": [
  {
    "hooks": [
      {
        "type": "command",
        "command": "uv run --offline --no-project --managed-python --python '>=3.11' --no-config --exclude-newer '3 days' python \"${CLAUDE_PLUGIN_ROOT}/hooks/git-hygiene-guard.py\"",
        "timeout": 10
      }
    ]
  }
]
```

The rest of this section describes the check when it is registered.

Multica tasks skip this check when `MULTICA_TASK_ID` is non-empty. Multica owns
its generated runtime files and task completion flow. Other hooks remain active,
and sessions outside Multica still run the Git hygiene check.

The script runs when the agent is about to stop. It runs `git status --porcelain` in the repository that contains the
session's working directory. If anything is uncommitted, it blocks the stop
once, lists up to 80 changed paths, and tells the agent to:

- commit completed work it owns,
- otherwise ignore, stash, keep as explicit work in progress, or remove its own
  changes,
- leave unrelated or pre-existing changes alone.

The second stop in the same prompt is allowed, so an instruction to leave work
uncommitted still wins.

Claude Code runs it on the `Stop` event. It blocks with
`{"decision":"block","reason":...}` and treats `stop_hook_active` as the retry.
Any error allows the stop, for example no repository, a Git command that times
out, or hook input it cannot read.

Limits:

- The check keeps no state, so changes that existed before the session are
  listed too. The instructions tell the agent to leave them alone.
- Only the repository at the working directory is checked. Changes made in
  another repository, for example with `git -C`, are not.
- If another `Stop` hook blocks while the tree is clean, Claude Code marks the
  continuation with `stop_hook_active`, and changes made during it are
  not checked when it stops.

## Commit attribution guard

The `commit-trailer` subcommand blocks shell commands that write commit, tag,
or pull request text containing an AI attribution line: a `Co-Authored-By`
trailer that names Claude, Anthropic, Codex, OpenAI, Copilot, or Cursor, a "Generated with Claude Code" footer, or a
`claude.ai/code/` session link. It checks `git commit`, `merge`, `tag`, `notes`,
[git-spice](https://abhinav.github.io/git-spice/) (`gs`), and
`gh pr`/`gh issue`, including heredocs and files passed with `-F`, `--file`, or
`--body-file`.

Claude Code adds these lines because it asks the model to. Setting `commit`
and `pr` to empty strings under `attribution` in `settings.json` turns that
request off, and the [machine setup](setup.md) does this. The hook catches the
lines when the model adds them anyway. On an internal error it allows the
command, so a bug in the hook cannot block every shell call.

## Context budget

The `context-budget` subcommand lets the agent compact at a point it chooses instead of in the middle of a step. Hook input does not
include the context size, so after each tool call and each prompt the hook
reads the token usage of the last main-conversation reply from the transcript.
It compares that with the numeric `autoCompactWindow` setting, taken from the
project's `.claude/settings.local.json`, then `.claude/settings.json`, then the
user's `settings.json`. From 75% it adds a note to the agent's context that
asks it to compact at the next natural boundary with the `self-compact` skill.
The note names a handoff note path. The path is `handoff.md` in the session's scratchpad
directory when Claude Code provides one. Otherwise it is
`$XDG_STATE_HOME/ramtoshiya/handoff/<session id>.md`, or the same path under
`~/.local/state`. It repeats once at each
further five points, at 80%, 85%, and so on, and starts over after a
compaction. When Claude Code starts again after a compaction and the handoff
note exists, the hook tells the agent to read it.

The hook cannot start a compaction, and its note is the same in every tool.
The `self-compact` skill follows the `compact` entry of the tool's
[reference](tool-contract.md) when the session has one. bb has such an
entry, and [Agent plugins](agent-pack.md) describes its helper and
concurrency limits. Without one, the agent keeps the note current and
Claude Code compacts automatically.

Limits:

- The hook is silent when `autoCompactWindow` is missing or `auto`, and it
  does not see the `--autocompact` flag.
- The usage comes from the last reply, so it lags by one tool result. A large
  result can take the context past the window before the warning shows.
- Subagent tool calls do not trigger it, because a subagent cannot compact the
  main conversation.
- The last warned band per session is kept in
  `$XDG_STATE_HOME/ramtoshiya/context-budget.json`, or
  `~/.local/state/ramtoshiya/context-budget.json`, for the newest 100 sessions.
- On any error the hook adds nothing.

## Hermes learning hooks

`plugins/ramtoshiya-cc/hermes-learning/hook.py` serves the Hermes learning
store that [Agent plugins](agent-pack.md) describes. The store is
`~/.hermes/profiles/coder`, or the directory in `HERMES_LEARNING_HOME`.

- When a session starts, is cleared, or compacts, the hook links each learned
  skill of the store into `claude-skills-plugin/skills/` inside the store and
  removes stale links. Hermes's bundled skills and hidden folders such as
  `.archive` are left out. It then adds the store's `USER.md` and `MEMORY.md`
  and the learning instructions for the session's role to the session context,
  and starts Hermes's curator as a detached process. A resumed or forked session already has them in its
  conversation, so it gets nothing.
- After a Skill tool call whose skill is `hermes-skills:<folder>`, the hook
  runs Hermes's `bump_view` and `bump_use` from `tools/skill_usage.py` under
  the Hermes interpreter, the same pair Hermes's `skill_view` records. The
  record key is the skill's frontmatter `name`, which can differ from its
  folder name. This takes about two seconds.

The session start hook is silent when the store does not exist.
The usage hook finds the Hermes interpreter with `hermes
--print-runtime-command` and reports a missing Hermes as a system message.

## Tests

`dev/tests/plugins/test_global_package_guard.py`, `dev/tests/plugins/test_python_module_hint.py`,
`dev/tests/plugins/test_prose_hint.py`,
`dev/tests/plugins/test_git_hygiene_guard.py`,
`dev/tests/plugins/test_commit_trailer_guard.py`, `dev/tests/plugins/test_context_budget.py`, and
`dev/tests/plugins/test_hermes_learning.py` cover the rules.
`dev/tests/plugins/test_antigravity_hooks.py` covers the Antigravity input,
answer, session start injection, and registration. Run them with
`npm test`, which builds the Go program first.
