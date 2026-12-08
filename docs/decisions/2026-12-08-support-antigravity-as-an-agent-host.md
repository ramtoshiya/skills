# Antigravity is an agent host that this repository's setup supports

Relations: adds a second host after the Codex host was removed from the agent sync. [Setups fit the current subscription tier](2026-11-27-fit-setups-to-current-subscription-tier.md) still applies to what the setup turns on.

## Owner's words

"antigravity를 활용해보고자 합니다. 이 머신에 설치 진행하고, 이 레포에서의 스킬 등 셋업이 antigravity를 지원하게 각종 작업을 진행하세요. 필요하다면 그때그때 질문하세요." (2026-12-08 20:44 +09:00, bb thread thr_837etnw648, the opening message)

## Situation

The agent sync installed this repository's plugins, the third-party skills in the marketplace, and the shared preferences into Claude Code only. Codex had been a second host until the sync dropped it. Google Antigravity, a desktop app with the `agy` CLI, reads skills, plugins, hooks, and global instructions from `~/.gemini`. The owner asked to install it on this Mac and make the repository's setup support it.

## Scope

Installing Antigravity on the owner's Mac, and the parts of this repository's setup that load into an agent: the plugins' skills and hooks, the third-party skills, and the shared preferences. The owner left the choice of mechanism to the agent and asked to be consulted when a choice needs them.
