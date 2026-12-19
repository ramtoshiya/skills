# Antigravity sessions can read and write the Hermes learning store

Relations: extends [Antigravity is an agent host that this repository's setup supports](2026-12-08-support-antigravity-as-an-agent-host.md).

## Owner's words

"`hermes-learning` 은 동일하게 쓰기도 가능하게 합니다." (2026-12-19 13:09 +09:00, bb thread thr_nc5ytq56v4 msg 2)

## Situation

Reviewing the Antigravity hook parity plan, which offered a choice between read-only Hermes memory and skill injection or full read-write `hermes-learning` parity with Claude Code (with `TOOL_PARENT_THREAD_ID` gating child threads to read-only).

## Scope

Antigravity's `hermes-learning` integration (`plugins/ramtoshiya/hooks/`, `plugins/ramtoshiya-cc/hermes-learning/hook.py`, `setup/agents/sync.py`, and `bb-plugins/tool-reference/server.js`).

## Rules out

- Limiting top-level Antigravity sessions to read-only Hermes access.
