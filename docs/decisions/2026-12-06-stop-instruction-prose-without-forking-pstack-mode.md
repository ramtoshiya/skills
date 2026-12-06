# Agents turn repository lessons and decisions into checks and code before prose, through this repository and not the pstack-mode fork

## Owner's words

"제 스탠스를 말하자면,

- fork는 되도록 건드리고싶지 않습니다. 즉 가능하다면 pstack-mode 수정 없이 모든 요구사항이 커버되면 좋겠습니다.
- 현재 claude code를 사용하고 있는데, 환경변수 등으로 `.claude/rules` 자체를 off할 수 있으면 이런 동작이 사라질 수 있는지도 궁금합니다. 즉 쉽게 가는 다른 길도 있는지도 알아보고 싶습니다." (2026-12-06 18:24 +09:00, bb thread thr_ni8y6re6na, msg 1862)

"LGTM" (2026-12-06 18:32 +09:00, bb thread thr_ni8y6re6na, msg 2450)

## Situation

An audit of the contest-automation repository found that agent lesson pages grew from 0 to 78 KB in six days and owner-decision rule pages from 44 KB to 113 KB in nine days. About three quarters of the lesson items could be replaced by a tool fix, a check, or deletion, and about 70% of the rule-page items restated product requirements that spec documents already held. Four sources in this repository and the pstack-mode fork caused it: the Hermes learning instructions told every session to write a repository lesson into the repository's agent docs, worker threads ended with up to five lesson proposals, the decision check failed unless a rule page cited every active decision, and the no-comments review scanned code comments but not Markdown prose.

The agent proposed three changes: lessons go first into a tool fix or check, a decision counts as cited where a spec section a topic page points to cites it, and a review of added instruction prose. After the first message above, the agent showed that the Claude Code setting `claudeMdExcludes` can stop `.claude/rules` from loading, that the writers keep writing when it does, and that a hook in this repository's plugin can put the review note in front of the agent without changing the fork. The owner answered "LGTM" to that plan.

## Scope

- The Hermes learning instructions and the daily memory consolidation in `plugins/ramtoshiya-cc/hermes-learning/` and `dev/automation/memory-consolidation/`.
- The `owner-decisions` skill, its check and templates, and the "Owner decisions" section of the shared preferences.
- A hook in the `ramtoshiya` plugin that reacts when an agent adds lines to agent instruction files.

## Rules out

- Changing the pstack-mode fork for this goal, unless no other route covers a requirement.
- Turning off `.claude/rules` loading as the fix, because it stops reading the prose but not writing it.
