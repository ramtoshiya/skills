# Antigravity always uses Accept edits mode without manual selection

Relations: extends [Antigravity is an agent host that this repository's setup supports](2026-12-08-support-antigravity-as-an-agent-host.md).

## Owner's words

"(첨부 스크린샷 참조) claude code와는 달리 agy는 \"Mode\"와 \"Permission\" 이 구분되어 있고 Mode의 기본값이 \"Default\" 인 것으로 보이는데, 항상 \"Accept edits\" 만 사용하게 합시다. 사람이나 에이전트가 귀찮게 선택해야 할 일이 없게 합시다." (2026-12-19 13:09 +09:00, bb thread thr_nc5ytq56v4 msg 2)

## Situation

Viewing the bb composer bar for `acp-antigravity`, which showed a separate `Mode` dropdown (`Default`, `Accept edits`, `Auto`, `Plan`) defaulting to `Default` next to bb's `Permission` (`Full Access`) dropdown, unlike Claude Code which exposes only `Permission`.

## Scope

All Antigravity ACP and CLI sessions (`setup/agents/agy-acp.py` and the `~/.gemini/antigravity-cli/settings.json` entry managed by `setup/agents/sync.py`).

## Rules out

- Leaving `Default` as the startup mode.
- Requiring humans or agents to pick `Accept edits` per thread or pass `--option mode=accept-edits`.
