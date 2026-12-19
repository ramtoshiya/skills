---
paths:
  - "plugins/ramtoshiya/skills/worker-routing/**"
  - "bb-plugins/tool-reference/skills/tool-reference/references/workers.md"
  - "dev/tests/plugins/newest-model.test.mjs"
  - "dev/tests/plugins/test_quota_pace.py"
  - "dev/automation/upstream-updates/updates.mjs"
---

# Worker routing

- Workers run on Claude or on Gemini Helium and Gemini Neon through Antigravity, and never on Codex, GPT or `claudex`. No skill or script routes work to Codex, and an agent never looks for, checks quota on, or designs for a Codex worker. [What the plugins contain](../../docs/agent-pack.md#what-the-plugins-contain) states the rows, the side choice by usage pace, cross-model checks and urgency. ([Workers run on Claude or Gemini Neon, with the side picked by usage pace](../../docs/decisions/2026-12-19-route-workers-to-claude-or-gemini-neon-by-usage-pace.md), [Use Gemini Helium at high effort for the Sonnet-level row](../../docs/decisions/2026-12-19-use-gemini-helium-high-for-sonnet-row.md), [Codex is not used](../../docs/decisions/2026-12-19-codex-is-not-used.md), [Codex routing leaves worker-routing after the GPT subscription ended](../../docs/decisions/2026-12-04-take-codex-routing-out-of-worker-routing.md))
- Only an actual usage-limit error stops work, never a quota reading or projection, and agents mention quota to the owner only after such an error. ([Quota projections never make agents stop or hold work](../../docs/decisions/2026-11-29-quota-projections-never-stop-work.md))
