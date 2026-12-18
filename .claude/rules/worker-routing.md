---
paths:
  - "plugins/ramtoshiya/skills/worker-routing/**"
  - "dev/tests/plugins/newest-model.test.mjs"
  - "dev/automation/upstream-updates/updates.mjs"
---

# Worker routing

- Every worker runs on Claude. No skill or script routes work to Codex, GPT or `claudex`, and an agent never looks for, checks quota on, or designs for a Codex worker. ([Codex is not used](../../docs/decisions/2026-12-19-codex-is-not-used.md), [Codex routing leaves worker-routing after the GPT subscription ended](../../docs/decisions/2026-12-04-take-codex-routing-out-of-worker-routing.md))
- Only an actual usage-limit error stops work, never a quota reading or projection, and agents mention quota to the owner only after such an error. ([Quota projections never make agents stop or hold work](../../docs/decisions/2026-11-29-quota-projections-never-stop-work.md))
