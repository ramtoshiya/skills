# Use Gemini Helium at high effort for the Sonnet-level row

Relations: narrows [Workers run on Claude or Gemini Neon, with the side picked by usage pace](2026-12-19-route-workers-to-claude-or-gemini-neon-by-usage-pace.md) and [Default workers to Sonnet-level and self-split Opus pieces](2026-12-19-default-workers-to-sonnet-and-self-split-opus-pieces.md). The Sonnet-level row on the `gemini` side moves from Gemini Neon at medium effort to Gemini Helium at high effort. The Opus-level row (`opus` `high` or `neon` `xhigh`), weekly usage pace routing, opposite-side cross-model checks, self-splitting, and Claude-only urgency stay in force.

## Owner's words

"/mode /Users/haeram/workspaces/skills/plugins/ramtoshiya/skills/worker-routing/SKILL.md 의 sonnet급 gemini model으로 helium high 를 사용하게 합시다." (2026-12-19 13:07 +09:00, bb thread thr_byftjit9nv event 2)

## Situation

The `worker-routing` skill placed the Sonnet-level row on Gemini Neon at medium effort (`neon` `medium`) and the Opus-level row on Gemini Neon at xhigh effort (`neon` `xhigh`). The `acp-antigravity` catalog also offered Gemini Helium (`gemini-helium`) with `low`, `medium`, `high`, and `xhigh` reasoning efforts.

## Scope

The `gemini` side of the Sonnet-level row in `worker-routing` runs on Gemini Helium at high effort (`helium` `high`). The `newest-model` script accepts both `helium` and `neon` for `acp-antigravity`. Stepping up a Sonnet-level Gemini worker on the same side moves from `helium` `high` to `neon` `xhigh`, and urgency moves a worker on Helium or Neon to Claude by handoff.

## Rules out

- Using Gemini Neon at medium effort as the Sonnet-level row on the `gemini` side.
