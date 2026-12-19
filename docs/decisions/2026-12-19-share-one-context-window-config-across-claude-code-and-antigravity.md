# Claude Code and Antigravity share one context-window setting

Relations: extends [Antigravity is an agent host that this repository's setup supports](2026-12-08-support-antigravity-as-an-agent-host.md).

## Owner's words

"콘텍스트 사이즈와 경고는 현 claude code와 동일하게 합시다. 이거 두 하네스가 다른 설정으로 분리되지 않고 하나의 설정을 따르게 설계 및 구현하세요." (2026-12-19 13:09 +09:00, bb thread thr_nc5ytq56v4 msg 2)

## Situation

Setting up Google Antigravity (`agy` 1.6.1, `acp-antigravity` in bb) to match Claude Code for daily work. Claude Code already used `autoCompactWindow: 300000` in `setup/agents/claude-settings.json`, while Antigravity had no unified context ceiling or budget warning.

## Scope

All context-window auto-compaction ceilings and context-budget warning thresholds across Claude Code and Antigravity (`setup/agents/context-budget.json`, `setup/agents/sync.py`, `setup/agents/agy-acp.py`, and `plugins/ramtoshiya/hooks/budget.go`).

## Rules out

- Separate per-tool context-window configuration files or duplicated window numbers.
