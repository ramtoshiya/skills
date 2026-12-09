# Emil Kowalski's skills install from upstream's own marketplace, not as an entry of this repository

## Owner's words

"emil 스킬을 이 레포가 관리하는게 아니라 그냥 설치하는 스타일으로 바꿉시다. 즉 모든 스킬을 자동으로 다 사용하게 하고자 합니다." (2026-12-10 08:06 +09:00, bb thread thr_uvk8tjzmah event 133)

In English: let this repository stop managing the emil skills and just install them, so that every skill is used automatically.

"agy에도 동일하게 적용되게 합시다." (2026-12-10 08:20 +09:00, bb thread thr_uvk8tjzmah event 424)

In English: apply the same to Antigravity (`agy`) as well.

## Situation

The `emil` entry in `.claude-plugin/marketplace.json` pinned `emilkowalski/skills` by commit and listed 21 skills by name. The daily upstream update had just moved the pin and left the new `interrupt-ui` skill out of the list, as the update policy requires for new skills, while `ask-emil` already pointed to it. The upstream repository is itself a Claude Code plugin named `emil` in a marketplace named `emilkowalski`. Antigravity received the 21 listed skills through this repository's agent sync, and it has no way to add a third-party marketplace.

## Scope

Emil Kowalski's skills. They have no entry, watch list, or update notes in this repository. They install from upstream's marketplace with every skill upstream ships, and follow upstream through Claude Code's marketplace auto-update. Antigravity loads the same skills from that marketplace's copy on disk, set in the user's own Antigravity configuration.

## Rules out

- A pinned entry with a hand-picked `skills` list for these skills.
- Reviewing each upstream change in the daily update run before it reaches this Mac.
