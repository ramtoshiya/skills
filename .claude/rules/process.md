# Process

These rules apply to all work in this repository and load in every Claude Code session. Each rule links the owner decisions it comes from. The other pages in this folder hold the rules for one part of the code each, and start with `paths:` frontmatter that names the files they govern.

- Keep tool defaults, model lists and worker routing within what the current
  subscriptions include. ([Setups fit the current subscription
  tier](../../docs/decisions/2026-11-27-fit-setups-to-current-subscription-tier.md))
- Prefer a setup that follows the account by itself, such as a model list
  filtered in one place or a quota reading, over model names fixed in several
  places. (An agent inferred this. The owner has not confirmed it.)
- Make changes that keep agent instruction prose from growing in this
  repository's plugins and skills, not in the pstack-mode fork, unless no
  other route covers a requirement. ([Agents turn repository lessons and
  decisions into checks and code before prose, through this repository and not
  the pstack-mode fork](../../docs/decisions/2026-12-06-stop-instruction-prose-without-forking-pstack-mode.md))
- Write hooks, skills and shared preferences so that they install and work
  without bb, and keep what needs bb in files that only a bb setup loads.
  ([The repository's bb dependence moves behind a tool-neutral contract first,
  and its tool-neutral part works without
  bb](../../docs/decisions/2026-12-09-separate-bb-dependence-behind-a-tool-neutral-contract.md))
- Brief progress on long tasks as [Progress
  briefings](../../setup/agents/preferences.md#progress-briefings) in the
  shared preferences says.
