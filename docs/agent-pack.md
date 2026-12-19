# Agent plugins

This repository has two Claude Code plugins, `ramtoshiya` and `ramtoshiya-cc`.
Claude Code installs them from the marketplace file
`.claude-plugin/marketplace.json`, which also lists the
[third-party skills](upstream-skills.md). The marketplace also lists
`background-tools`, the Claude Code half of the
[background-tools bb plugin](../bb-plugins/background-tools/README.md), which
documents it. [Antigravity](#antigravity) loads `ramtoshiya` and the
third-party skills too.

## What the plugins contain

`ramtoshiya` skills:

| Skill | What it does | Needs |
| --- | --- | --- |
| `figma-rest` | Reads Figma files, tokens, and rendered nodes through the REST API instead of the Figma MCP server | A Figma personal access token in the `FIGMA_TOKEN` environment variable, or as a `FIGMA_TOKEN=<token>` line in `~/.config/agent-secrets/figma.env` |
| `excalidraw-board` | Reads and draws on shared excalidraw.com rooms, and exports selected saved objects as PNG | The separately installed `excalidraw-board` command on `PATH`, described in [its README](../tools/excalidraw-board/README.md). PNG export also needs [excalidraw-web-export](../tools/excalidraw-web-export/README.md) and headless Chrome/Chromium |
| `github-actions-authoring` | Checks official releases, a 72-hour cooldown, compatibility, and full commit pins before editing GitHub Actions workflows or action metadata | Git, authenticated `gh` access, `actionlint`, `zizmor`, and the target repository's test runner on `PATH` |
| `visible-chrome` | Opens a persistent visible Chrome profile for user sign-in and CDP automation. `dev/verification/visible-chrome/focus.sh virtual` or `focus.sh fallback` opens, reuses, and closes a profile in corner placement, checks that the frontmost app never changes and that the page reports visible, not WebDriver, and ticking, then checks that front placement brings Chrome to the front. `virtual` also requires the BetterDisplay virtual display, and `fallback` stubs the BetterDisplay CLI to fail. It drives the desktop, so first take a turn with `takeaturn desktop` | macOS, Google Chrome, and Node.js with built-in WebSocket support. BetterDisplay, its CLI, and Swift are optional for unattended placement. |
| `imagegen` | Generates and edits images with OpenAI GPT Image or xAI Grok Imagine through an OpenAI-compatible Images API | uv, and an API key or proxy in the environment (see the skill's [setup routes](../plugins/ramtoshiya/skills/imagegen/references/setup.md)) |
| `impeccable-interview` | Clarifies or resumes a product task and saves approved interview context in an Impeccable surface brief | An already-installed native Impeccable CLI supporting surface-brief v1 and Python 3.11+ (standard library only). See [native engine resolution and validation](../plugins/ramtoshiya/skills/impeccable-interview/README.md) |
| `mermaid-check` | Runs the Mermaid parser over diagrams before the agent delivers them | Node.js. The first run downloads `@mermaid-js/mermaid-cli` 12.0.0 through `npx` |
| `owner-decisions` | Records the user's decisions that govern a repository's later work, not choices that steer one task, as date-named files with the user's words, gives what each requires one home in a test, check, doc section, or `.claude/rules/` topic page that links to it, and sets up any repository, including an empty one, with a `decisions.py` script that lists records and checks names, links, and citations | Python 3.9+ and Git |
| `read-x` | Reads public X posts, threads, profiles, and searches through the mdfromx HTTP API. Searches Japanese posts through Yahoo! JAPAN realtime search, and posts in other languages through DuckDuckGo, in a visible Chrome that `visible-chrome` opens, because the Yahoo index covers Japanese posts nearly completely and other languages only sparsely | HTTP access to [mdfromx](https://mdfromx.com/) and curl. Google Chrome and Node.js for the Yahoo and DuckDuckGo searches |
| `reorganize-commits` | Rewrites the current branch's commits into reviewable chunks. Runs only when you invoke it | Git |
| `self-compact` | Compacts the conversation at a boundary the agent picks and resumes from a handoff note without you | A tool whose [reference](tool-contract.md) has a `compact` entry, such as bb with Claude Code or Antigravity and the tool-reference bb plugin. Node.js and the `bb` CLI in bb |
| `stable-refs` | Gives documents and plans permanent identifiers that survive edits | Nothing |
| `ui-lenses` | Applies the Modern Web Guidance and Emil Kowalski lenses, and lenses a repository adds, to every web UI change: before building, a hook names the guides or skill to consult, and after building, fresh reviewers check the diff and the session cannot end, or the repository's landing command run, until each finding is fixed or rejected with a reason. A rule that recurs must be encoded as a check | Python 3.9+, Git, and Node.js with `npx` for Modern Web Guidance. The Emil reviewer reads the `emil` plugin's skills |
| `windowserver-ports` | Keeps tools on macOS from filling WindowServer's Mach port space, which logs the user out. Loads for code and for advice that starts display-touching processes repeatedly, such as parallel browser checks: which processes connect, how to deny file-only processes, how to measure dead names, and how to check a macOS update for a fix | macOS. Exact counts need `sudo lsmp`. Checking how close the Mac is needs the separately installed [windowserver-ports](../tools/windowserver-ports/README.md) command on `PATH` |
| `worker-routing` | Supplies the shared model, effort, usage-limit, urgency, retry, and escalation policy that agents follow when they start Claude and Gemini workers, a `newest-model` script that prints the model to pass for each family, and a `quota-pace.py` script that picks the side from weekly and 5-hour usage | The agent CLI's own subagent tool, or the `spawn` entry of a tool's [reference](tool-contract.md) when that tool is missing |

The `codex-session-reader` skill is inactive. Its source remains in
[`dev/disabled-skills/codex-session-reader`](../dev/disabled-skills/codex-session-reader/SKILL.md),
outside the plugin's skill directory. To enable it, move the directory back to
`plugins/ramtoshiya/skills/` and reinstall the plugin.

The GitHub Actions skill applies to `.github/workflows/*.yml`,
`.github/workflows/*.yaml`, `action.yml`, and `action.yaml`, including changes that
do not explicitly update versions. It inventories remote dependencies and stops
when official release age, tag provenance, or compatibility cannot be verified.
It requires `actionlint`, `zizmor`, repository tests, and a safe affected workflow
run when feasible. Tool versions and advisories need review too. The skill never
installs missing tools and never enables verbose/debug `zizmor` logging with a
GitHub token present. Follow the target repository's documented setup step for
missing tools, or [Machine setup](setup.md) for this repository. These are agent
instructions, not automatic hook enforcement.

The `self-compact` skill compacts the conversation earlier than the host would,
at a boundary the agent picks. A context budget reminder asks for it from 75%
of the compaction window. In Claude Code the reminder comes from the
`ramtoshiya-cc` hook. In Antigravity it comes from the `ramtoshiya`
`PreInvocation` hook. Both hosts read the same `autoCompactWindow` setting. The
agent finishes its step and writes a handoff note first.

- In BB a helper from the
  [tool-reference](../bb-plugins/tool-reference/README.md) bb plugin uses the
  installed `bb` CLI and Node.js to wait for the turn to end and request
  native compaction. It queues the resume while the compaction turn runs and
  moves it ahead of every other queued message, so the resume is the first
  prompt after compaction, before any mail or notice that arrived meanwhile. It
  withdraws the queued resume when the matching turn does not report an actual
  compaction boundary and successful completion. In the `claude-code` provider,
  the agent launches the helper as a Bash background task with completion
  notifications. In the `acp-antigravity` provider, the agent launches it with
  `run_command`, `WaitMsBeforeAsync: 500`, and `IsDaemon: true`, because a
  non-daemon background command holds `turn/completed` open in `agy acp`.
  `IsDaemon: true` lets the turn complete and still delivers a wakeup message
  with the exit code and output if the helper fails after turn end.
  The helper allows input BB already accepted into the active turn before
  preparation. New input during preparation still stops the helper. Other
  providers, pending work, interactions, and missing proof keep the handoff
  note and stop the helper. Queued work before the request stops it, but
  messages that the mail bb plugin holds in a thread's inbox do not count.
  Messages that queue after the compaction request
  do not stop it. If another message still starts the first turn, the helper
  fails and names the queued resume. The helper tries a read-only `bb` call
  again when an attempt times out and never repeats a call that sends or
  changes something. Its errors name the command and the timeout, or the exit
  code and stderr. The helper needs exclusive control of the
  thread. Do not send new prompts until it finishes.
- Other hosts use their automatic compaction. In Claude Code and Antigravity,
  the hook points the agent to the handoff note after compaction.

The `worker-routing` skill picks each worker's model and side: Claude or Gemini
Helium and Gemini Neon through Antigravity by weekly usage pace
([record](decisions/2026-12-19-route-workers-to-claude-or-gemini-neon-by-usage-pace.md),
[record](decisions/2026-12-19-use-gemini-helium-high-for-sonnet-row.md)),
never Codex, GPT, or claudex
([record](decisions/2026-12-19-codex-is-not-used.md)). Delegators pass unsplit
tasks to a Sonnet-level worker with the rejecting check, and that worker starts
any Opus-level piece itself on the Opus row
([record](decisions/2026-12-19-default-workers-to-sonnet-and-self-split-opus-pieces.md)).

| Work | Claude | Gemini |
| --- | --- | --- |
| Default: existing-pattern work a check can reject (debugging after repro, cross-component changes, fixed-criteria reads, reporting) | Sonnet, high effort | Helium, high effort |
| Only unchecked judgments, or work creating a new pattern later agents will copy | Opus, high effort | Neon, xhigh effort |
| Cross-model seat (workflow-required or chosen for a second view, not after every worker) | Work Gemini produced | Work Claude produced |
| Urgent work | Sonnet, or Fable for Opus | Never |

- Every model an agent passes comes from `scripts/newest-model <family>`. For
  Claude it prints the family alias (such as `opus`), and for `helium` or `neon`
  it reads `bb provider models acp-antigravity --json` on stdin and prints the
  newest Gemini Helium or Gemini Neon ID. In bb,
  [newest-model-guard](../bb-plugins/newest-model-guard/README.md) rejects an
  agent-started thread whose Claude model is older than the catalog lists, and
  does not compare Gemini IDs.
- Before a batch of workers the agent pipes bb's Provider usage Claude reading
  into `scripts/quota-pace.py`. It reads Gemini with `agy usage --json` (using
  no quota), falls back to `quotio-cli` for Claude, projects weekly use from
  the last 24 hours, and picks the lower projection while a side fits under
  100%, or the most weekly quota remaining (breaking ties by lower pace) when
  every eligible side is at or projected past 100%. It reads 5-hour windows
  on both sides when present and steers new workers away from a side projected
  to hit its 5-hour limit inside a 30-minute work horizon unless that window
  resets within 30 minutes, falling back to the roomiest weekly side when all
  eligible sides are projected saturated
  ([record](decisions/2026-12-19-handle-five-hour-limits-bidirectionally-for-cache-cost.md)).
  Samples stay without account names in
  `~/.local/state/ramtoshiya/quota-samples.json`, supplemented by Quotio's
  Claude history when present.
- A cross-model seat runs on the opposite side at its own row, using the
  workflow's fallback if that side cannot run.
- Gemini workers start only as bb threads, through the `spawn` entry of the
  [tool-reference](../bb-plugins/tool-reference/README.md) bb plugin. Outside
  bb every worker runs on Claude.
- Work is urgent when you say so, or, at the agent's judgement, when a shared
  gate such as `main`'s check stopped landing on two or more branches. Urgent
  work runs on Claude, and a top-tier row moves from Opus to Fable. For
  anything else the agent proposes urgency to you instead of switching.
- Quota readings and projections only pick the side. They never make an agent
  hold, shrink, or slow down work. When a running non-urgent worker hits a
  5-hour limit (Claude or Gemini), it waits on the same side to keep its warm
  prompt cache if the reset is within 30 minutes. If the reset exceeds 30
  minutes, `quota-pace.py --current-side <side>` compares both sides' weekly
  projections: it hands off when the opposite side fits, waits to protect an
  opposite side projected to run out when the current side fits, and keeps or
  moves to the side with the most weekly quota remaining (breaking ties by
  lower pace, and waiting on an exact tie) when both are at or projected past
  100%
  ([record](decisions/2026-12-19-handle-five-hour-limits-bidirectionally-for-cache-cost.md)).
  Urgent work always moves to Claude for speed. Weekly limits move the worker
  immediately to the other side. Short-limit automatic resume is handled by
  `provider-retry` on Claude Code and by `agy-usage` on Antigravity (which
  reports `Resets in XhYmZs.`). Only when neither side has room does the agent
  report the blocked role and the resets and wait. Only you redeem a reset
  credit.
- In bb, the Claude Code provider setting `subagentsDisabled` hides the
  `Agent`, `Task`, and `ListAgents` tools. The agent then starts every worker
  through the `spawn` entry of the
  [tool-reference](../bb-plugins/tool-reference/README.md) bb plugin, which
  uses `bb nest spawn` from the [nest](../bb-plugins/nest/README.md) bb
  plugin and works at any thread depth. It waits for the notification that
  the worker finished, and archives the worker afterward. The `~/.bb/AGENTS.md`
  file from [Machine setup](setup.md) lets it start those workers without
  asking you each time.

`ramtoshiya` hooks, described in [Hooks](hooks.md):

- A package and Python guard that checks each shell command before it runs.
- A commit attribution guard that blocks AI attribution lines in commits and
  pull requests.
- A Python module hint that points a failed import at `uv run --with` after a
  shell command.
- An instruction prose hint that tells the agent to turn each line it adds to
  an agent instruction file into a check or code change, or delete it.
- A Git hygiene check for the moment the agent is about to stop. It ships
  unregistered, so no agent runs it until you add it to `hooks/hooks.json`.

`ramtoshiya-cc` contains:

- The `claude-design-direct` skill, which edits and previews claude.ai/design
  projects through Claude Code's `DesignSync` tool.
- A context budget hook for the shared `self-compact` skill. From 75% of the
  numeric `autoCompactWindow` setting, it asks the agent once per five-point
  band to compact at the next natural boundary. After a compaction it points
  the agent to the handoff note.
- The `hermes-learning` command and two hooks, which give every Claude Code
  session the memory and skills of a Hermes profile. The next section
  describes them.

Excalidraw board requests update a shared room. A `.excalidraw` attachment is
an export or an agreed fallback, not a replacement for that room. The agent
reports saved content separately from browser display and stops if read-back
content is missing or different. It shares room ids, not secret room links.

The board skill's offline policy evaluations use simulated room state and do
not publish drawings. Run them explicitly with an authenticated Claude Code:

```sh
node dev/evals/excalidraw-skill/run.mjs plugins/ramtoshiya/skills/excalidraw-board/SKILL.md /path/to/eval-results
```

These evaluations check the model's delivery decisions, not the CLI protocol
or live browser synchronization. `npm test` runs the CLI's automated tests.

### Hermes learning in Claude Code

A [Hermes Agent](https://github.com/NousResearch/hermes-agent) profile stores
what agents learn: `memories/USER.md` and `memories/MEMORY.md`, skills under
`skills/` with their use counts in `skills/.usage.json`, and the curator that
archives skills nobody uses. `ramtoshiya-cc` connects Claude Code sessions,
including claudex sessions, to the profile at `~/.hermes/profiles/coder`. Set
`HERMES_LEARNING_HOME` to use another profile directory. Create the profile
once with `hermes profile create coder --no-skills --no-credentials --no-alias`.
Only the store is used. No Hermes agent runs in it.

- When a session starts, a hook adds the profile's `USER.md` and `MEMORY.md`
  to its context. The skills load as the `hermes-skills` plugin through the
  `CLAUDE_CODE_PLUGIN_DIRS` user setting that the [machine setup](setup.md)
  writes once the profile exists. A Skill tool use of one of them counts in `skills/.usage.json`.
  [Hooks](hooks.md) has the details.
- The `hermes-learning` command runs Hermes's own `memory`, `skill_manage`,
  and `skill_view` tools, so Hermes's validation, size limits, security scan,
  and usage records apply. Agents run it through Bash. `hermes-learning schema
  <tool>` prints a tool's arguments, and `hermes-learning <tool>` takes the
  arguments as JSON on stdin. A call takes about one second for `memory` and
  two for the skill tools.
- It is a command and not an MCP server because of claudex. Loading an MCP
  tool through ToolSearch changes the request's tool list, and the claudex
  proxy route then misses the prompt cache for the whole conversation. A Bash
  call leaves the tool list unchanged.
- The session start hook adds the learning instructions with the command's
  full path, and starts Hermes's curator in the background, because no Hermes
  agent runs for the profile otherwise. The curator acts once its interval has
  passed and makes no model calls by default. It moves skills nobody uses to
  stale and then to the archive.
- The agent decides when to learn. The instructions tell it to record a lesson
  that a person or an agent in the conversation stated, or a tool result
  showed. Agents rarely stop a task to do this, so a daily pass also reads
  what the user wrote, as the consolidation bullet below describes.
- The instructions place a lesson by its scope. A lesson that holds only
  inside one repository goes into that repository as a change that makes it
  unnecessary, such as a tool that does the step itself, an error that names
  the fix, or a type, test, or check. Only a lesson that needs judgement
  becomes prose in that repository's agent docs. Either way it is committed
  with the change it came from, so it has Git history and changes with the
  code. A lesson that matters only for one class of task, including your preferences for that kind of work,
  goes into the skill that governs that class, because every session loads
  memory whatever its task. Memory keeps short facts that every session needs.
- Sessions only add memory entries when they can, and Hermes refuses an entry
  that does not fit. A bb automation in this repository's project runs
  `dev/automation/memory-consolidation/check.py` every day at 05:30 Asia/Seoul.
  When `MEMORY.md`, `USER.md`, or a learned skill changed since the last
  consolidation, or the user wrote to a bb thread since then, it starts a Full
  Access thread titled `Hermes memory consolidation <date>`. Otherwise it
  prints nothing and no model runs. The user corrects agents only in threads,
  so the check gives the thread each message the user typed after a thread's
  first message, with the end of the agent reply it answers. It leaves out a
  thread's first message, which bb cannot tell apart from an agent's brief,
  messages from other threads, and threads that another thread started. The
  thread records the lessons those messages carry, each with the date of the
  user's words. It leaves a decision about one repository to that
  repository's `docs/decisions/` and lists one with no record there. It then
  keeps each memory entry that every session needs, moves each entry that
  serves one class of task into that class's skill, drops entries that
  `~/.claude/CLAUDE.md` or a skill already says, and shortens a target still
  at 80% of its limit or more down to 60%. It does not edit other
  repositories itself. For lines of a learned skill that hold only inside one
  repository, it starts one worker thread in that repository's bb project
  with its own worktree, titled `Move learned lessons into <repository>`,
  unless such a thread is still open. The worker lands the lines through the
  repository's checks, and the consolidation thread removes from the store
  each line the repository's main then holds. Last it runs `check.py --mark`,
  which records the store's state and the time up to which it read messages
  in `consolidated.json` in the profile, so the next check counts only later
  changes and messages. Its reply lists every changed entry in full with the
  reason and every skill change, so a person can ask for any of them back.
  Nobody approves its changes first.

The command and the session start hook pick a role from
`TOOL_PARENT_THREAD_ID`, which a tool sets in a session that another session
started, as the [tool contract](tool-contract.md) describes. In bb the
[tool-reference](../bb-plugins/tool-reference/README.md) bb plugin sets it
for Claude Code, Claudex, and `acp-antigravity` threads that have a parent.

| Session | Instructions | Tools | Writes as |
| --- | --- | --- | --- |
| Another session started it (`TOOL_PARENT_THREAD_ID` is set) | End the final answer with `Learning proposals` | `skill_view` only | Nothing |
| Any other session, including a fork | Record lessons | All three | `foreground` |

The command needs Hermes's `hermes` command, on `PATH` or at
`~/.hermes/hermes-agent/.hermes/bin/hermes`, and the profile directory, and it
names whichever is missing. It writes outside the workspace, so in bb it needs
the Full Access permission mode. bb's other modes run Bash in Claude Code's
sandbox, which refuses those writes. A child thread inherits
the mode of the thread that started them.

## Requirements

The package guard, the commit attribution guard, the Python module hint, the
instruction prose hint, and the context budget hook are one Go program that you build in a clone of this repository with [mise](https://mise.jdx.dev/getting-started.html),
as Install describes. The other hooks run with
[uv](https://docs.astral.sh/uv/getting-started/installation/)
in offline mode, so a uv-managed Python 3.11 or newer must already be installed
(`uv python install` installs one). Check it with the command the hooks use:

```sh
uv run --offline --no-project --managed-python --python '>=3.11' --no-config --exclude-newer '3 days' python -V
```

The package guard blocks every command that resolves or installs packages,
including `uv run`, until the package manager has a minimum release age of at
least three days. Set it for each package manager you use:

| Package manager | Setting |
| --- | --- |
| npm | `min-release-age=3` in `~/.npmrc` (days) |
| pnpm | `minimumReleaseAge: 4320` in `~/Library/Preferences/pnpm/config.yaml` (minutes) |
| Yarn | `npmMinimalAgeGate: 4320` in `~/.yarnrc.yml` (minutes) |
| uv | `exclude-newer = "3 days"` in `~/.config/uv/uv.toml` |

A project's own config file can set them too. The
[machine setup](setup.md) writes the npm, pnpm, and uv settings.

The Go program compiles in two modules pinned to exact versions,
`mvdan.cc/sh/v3` and `github.com/BurntSushi/toml`. The plugins have no other
third-party dependencies. Tested with Claude Code 2.1.332, Antigravity CLI
1.5.26, and the Antigravity app 2.38.0.

## Install

Install [Claude Code](https://code.claude.com/docs/en/setup) from its own
instructions.

Git does not track the hook binary, so install from a local clone where it is
built. A marketplace added straight from GitHub has no binary, and its hooks
fail on every call. Clone the repository and build the binary:

```sh
git clone https://github.com/ramtoshiya/skills.git
cd skills
mise install --locked
mise run hooks:build
```

Then, from the clone:

```sh
claude plugin marketplace add "$PWD"
claude plugin install ramtoshiya@ramtoshiya --scope user
claude plugin install ramtoshiya-cc@ramtoshiya --scope user
```

Claude Code loads the plugins from the clone, so edits apply after a reload.
Restart Claude Code after installing, or run `/reload-plugins`.

## Synchronize a local checkout

For a managed installation of this repository and its selected third-party
packages, run these tasks from the checkout with [mise](https://mise.jdx.dev/getting-started.html):

```sh
mise run agents:status
mise run agents:sync
```

Once `mise run main:sync` has run in the checkout, a Git hook runs `sync`
after every change to `main`, as [Machine setup](setup.md) describes.
`status` makes no configuration changes or source downloads. Native inventory
commands may refresh their own metadata caches. The task exits nonzero for
missing packages, outdated contents, settings drift, or conflicts. Both tasks
report Claude Code as absent when `claude` is not on `PATH`, and
[Antigravity](#antigravity) as absent when `~/.gemini` is not a directory.
Repeat `--plugin NAME` to limit installation and retirement to named packages,
leaving other managed registrations and user settings alone. Unknown names are
errors. `--json` prints the results as JSON.

Without `--plugin`, both tasks also check or apply
common user settings and instructions across the local Claude profile
registry, and the cleanup of the old Antigravity instructions file. Each Claude profile reports both
results. Use the shared `~/.claude`
configuration for hosted sessions that should use the same preferences and
plugins. A host can select [claudex](../tools/claudex/README.md) as its
executable to route models per launch without a separate profile. Register
intentionally isolated profiles for policy reconciliation. The registry does
not select a launcher or install plugins. The package installer uses the
active `CLAUDE_CONFIG_DIR` and does not install plugins into every registered
profile. Run `mise run agents:settings:status` or
`mise run agents:settings:sync` for profile policy alone, without native plugin
commands. `mise bootstrap` uses that same settings sync task, so it does not
have different Claude merge rules. [Machine setup](setup.md) owns the profile
format, managed instruction block, common interaction rules, terminal
defaults, and runtime checks.

The marketplace supplies the exact third-party pins, and the tasks install
every entry. Adding an entry therefore declares an installation, not just a
marketplace listing, when using these tasks.

The tasks use Claude Code's native plugin commands and a marketplace
registered from this checkout. An existing marketplace registered elsewhere is
reported as a conflict rather than retargeted. Claude's `readFromFolder`, when
present, is its effective installation. Claude copies the plugin into its cache
once at install and never refreshes that copy, so sync replaces the copy with a
link to the folder and a path under the cache never holds an outdated copy.
Native installer results are checked against the approved source files.
Same-version cache problems are reported, never repaired with cache edits.

Sync also keeps the Hermes profiles level. In each profile under
`~/.hermes/profiles`, a skill directory named like a skill that a declared
package provides becomes a link to that skill in the package's folder, so Hermes
reads the current source. Other skills in the profile stay as they are, and no
skill is added. Edit such a skill in its source, because the profile holds no
copy of it.

Sync records owned paths, file fingerprints, and what Antigravity loads under
`$XDG_STATE_HOME/ramtoshiya-agents`, or `~/.local/state/ramtoshiya-agents`.
Third-party sources are fetched at the approved commit into that state
directory. Upstream files and local state stay outside this repository. A
repeated sync does not rewrite unchanged ownership state.

On first use, an existing installed copy must match an approved source before
sync adopts it. Local modifications are conflicts, not permission to replace
the files. Preserve the customization in a fork or resolve it manually
before retrying. After adoption, local changes to a managed installation also
produce a conflict.

Removing a declared package retires only its recorded registrations with
`claude plugin uninstall`, keeping the plugin's persistent data, and drops it
from the Antigravity manifests. Downloaded source checkouts are retained. A
package whose directory was deleted together with its entry is retired too.

Claude Code runs an installed plugin's hooks without a person approving them,
so review a hook before its plugin's pin reaches `main`.

Sync does not upgrade upstream pins, install agent executables or skill CLIs,
apply other dotfiles, or restart running sessions. Restart Claude Code after
changes. The status table verifies installed files and
configuration, not what an existing session has loaded.

## Antigravity

Google Antigravity, the desktop app and its `agy` CLI, is a supported agent
host ([decided
2026-12-08](decisions/2026-12-08-support-antigravity-as-an-agent-host.md)).
Install it from [its download page](https://antigravity.google/download), start
it once, and run `mise run agents:sync` in the checkout. Sync works on
Antigravity only through files and never runs `agy`.

| File | What sync keeps in it |
| --- | --- |
| `~/.local/state/ramtoshiya-agents/antigravity/plugins.json` | The folder of each plugin in this repository that has `.antigravity-plugin/plugin.json`, which is `ramtoshiya`. Antigravity reads it from the checkout, so edits need no sync. Sync owns the whole file |
| `~/.local/state/ramtoshiya-agents/antigravity/skills.json` | Each skill folder of each third-party package, at the pinned commit that sync downloaded, plus `~/.hermes/profiles/coder/claude-skills-plugin/skills` when that profile and its skills folder exist. Sync owns the whole file |
| `~/.local/state/ramtoshiya-agents/antigravity/bb-skills/` | One symlink per skill Antigravity loads, covering local plugin skills, managed third-party skills, user-added `entries` in `~/.gemini/config/skills.json` (respecting `include_only` and `exclude`), and Hermes learned skills when present. Sync removes stale symlinks and reports non-symlink entries or duplicate names with different targets as conflicts |
| `~/.gemini/config/plugins.json` and `skills.json` | One `inherits` entry that names the generated file of the same name. Your other keys and entries stay. A file that is not a JSON object, or whose `inherits` is not a list, is a conflict |
| `~/.gemini/antigravity-cli/settings.json` | Sets `agentMode` to `accept-edits` when `~/.gemini/antigravity-cli` exists, keeping all other keys |
| `~/.gemini/GEMINI.md` | Nothing. Sync removes its own managed block from an older run, keeps any other text, and deletes the file when nothing else remains. A file with malformed markers is a conflict and stays as it is |

`XDG_STATE_HOME` moves the two generated files. The cleanup of `GEMINI.md` also
runs in `mise run agents:settings:sync`.

Antigravity CLI and ACP sessions always use `Accept edits` mode without manual
selection, as
[Antigravity always uses Accept edits mode without manual selection](decisions/2026-12-19-always-use-accept-edits-mode-in-antigravity.md)
records. Sync sets `agentMode` to `accept-edits` in
`~/.gemini/antigravity-cli/settings.json`, and the `agy-acp` launcher switches
ACP sessions to `accept-edits` and strips the mode picker. To register
`agy-acp` as an ACP agent in bb:

```sh
bb plugin config provider-acp set customAgents '[{"id":"antigravity","displayName":"Antigravity","command":"'"$HOME"'/.local/bin/agy-acp","args":["acp"],"nativeSkillRoots":{"user":[".local/state/ramtoshiya-agents/antigravity/bb-skills"]},"supportsManualCompaction":true}]'
```

`supportsManualCompaction` allows `bb thread compact` on `acp-antigravity`, and
`nativeSkillRoots` points bb at the synced skill symlink directory.

For live probes, tool checks, and manual verification runs on Antigravity, use
Gemini Helium instead of Gemini Hydrogen, as
[Use Gemini Helium instead of Hydrogen for Antigravity live probes](decisions/2026-12-19-use-gemini-helium-for-antigravity-probes.md)
records. Both models have the same usage unit cost.

The shared preferences reach Antigravity through the `SessionStart` hook of
`ramtoshiya`, not through a rule file, because Antigravity cuts every rule file
at 24,000 bytes and the preferences are longer. At the start of each session the
hook injects the whole of `~/.claude/CLAUDE.md`, the file that sync fills with
the preferences, as a system message. The hook is silent when that file is
missing or empty. After a compaction checkpoint, `PreInvocation` re-injects
`~/.claude/CLAUDE.md`, the self-compact handoff note pointer if the note
exists, `pstack-mode` when active, and Hermes memory and role instructions
without starting another curator process. [Hooks](hooks.md) describes both
hooks.

What loads:

- `ramtoshiya`, with its skills and the hooks it registers for Antigravity: the
  package and Python guard, the commit attribution guard, the UI lens hooks,
  the Python module hint, the instruction prose hint, the context budget,
  `pstack-mode` activation, compaction recovery, and the Hermes learning memory
  snapshot and role instructions.
- The skills of every third-party package. Their hooks, agents, and commands
  do not load.
- Hermes learned skills from `~/.hermes/profiles/coder/claude-skills-plugin/skills`
  (or `HERMES_LEARNING_HOME`) when that profile and its skills folder exist.
- Skills you add yourself to `entries` in `~/.gemini/config/skills.json`,
  such as a third-party marketplace's copy that [Third-party
  skills](upstream-skills.md) describes.

What does not load:

- `ramtoshiya-cc` and `background-tools` work only in Claude Code. Sync reports
  them as `skipped`, so Hermes skill usage tracking on Claude Code's `Skill`
  tool does not run in Antigravity.

To see what a session loaded, run `/skills` and `/hooks` in `agy`, or open
Settings > Customizations in the app. The CLI reads skills again on every turn,
and `/skills reload` reloads them at once. Start a new session after a sync
that changes plugins, hooks, or instructions. A copy of a skill that you
imported or placed under `~/.gemini/config/` makes it appear twice. Remove an
imported plugin with `agy plugin uninstall`.

## Check that it works

In Claude Code, ask the agent to run these commands:

1. `git status` runs normally.
2. `pip --version` is blocked with a message that points to uv or a virtual
   environment's pip.

In Claude Code, `/plugin` lists the installed plugins. Each skill should appear
once in the agent's skill list. A loose copy of the same skill, for example in
`~/.claude/skills/` or `~/.agents/skills/`, makes it appear twice.

For each hosted Claude launch, start a fresh session through the actual host.
Check its environment for configuration and routing, including the
`CLAUDE_CONFIG_DIR` value, without exposing credentials. Check loaded
instructions and preferences and plugin and skill visibility. Use `/model`
and the proxy or provider's diagnostics to check the intended model and where
a request is sent. A settings check alone does not show what the session loaded
or where it sends requests.

## Update

The plugins have no `version` field, so Claude Code treats each commit of the
marketplace repository as a new version. Update the clone, run
`mise run hooks:build`, and restart Claude Code. If a session reports a missing
plugin file after an update, restart that session rather than repairing the
cache.

Do not repair a missing plugin version with cache edits or links to another
version. Use the install and runtime lifecycle above. For versioned third-party
plugins, also follow [Third-party skills](upstream-skills.md).

## How the files fit together

```text
.claude-plugin/marketplace.json            Marketplace read by Claude Code
plugins/ramtoshiya/.claude-plugin/plugin.json  Plugin manifest
plugins/ramtoshiya/skills/                     Skills
plugins/ramtoshiya/hooks/*.go, guard/, shell/  Go source of the hook program
plugins/ramtoshiya/hooks/ramtoshiya-hooks      The hook binary, built from that source and ignored by Git
plugins/ramtoshiya/hooks/git-hygiene-guard.py      Stop check, not registered
plugins/ramtoshiya/hooks/hooks.json            Hook registration
plugins/ramtoshiya/.antigravity-plugin/plugin.json  Antigravity plugin manifest
plugins/ramtoshiya/hooks.json                  Hook registration for Antigravity
plugins/ramtoshiya-cc/                         Skills and hooks of the `ramtoshiya-cc` plugin
plugins/ramtoshiya-cc/hooks/ramtoshiya-hooks   The same hook binary, built for `ramtoshiya-cc`
plugins/ramtoshiya-cc/hermes-learning/         Hermes learning command, hooks, and review prompt
```

The rules live only in the Go program and the hook scripts. The two
`hooks.json` files register them, one for each host.
