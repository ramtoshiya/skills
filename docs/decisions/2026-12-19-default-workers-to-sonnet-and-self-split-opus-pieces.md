# Default workers to Sonnet-level and let them start Opus-level pieces

Relations: narrows [Workers run on Claude or Gemini Neon, with the side picked by usage pace](2026-12-19-route-workers-to-claude-or-gemini-neon-by-usage-pace.md). That record's model rows, pace-based side choice, opposite-side cross-model rule, and Claude-only urgency rule stay in force. This record narrows what belongs on the Opus-level row, lets a Sonnet-level worker start Opus-level pieces itself instead of having the delegator pre-split, and clarifies when a cross-model seat is used.

## Owner's words

"쪼개는 작업조차 sonnet이 opus로 쪼개는 것이 가능하다고 생각하고 있었습니다. 처음부터 전부 쪼개서 줄 필요가 없다는 입장입니다." (2026-12-19 12:04 +09:00, bb thread thr_aew387yw9c event 300)

"a 그대로 쓰는게 어느정도 맞다는 생각도 들면서도, opus행 정의 자체가 너무 광범위한가 하는 느낌도 드네요. 예를 들면 "디버깅, 컴포넌트에 걸친 변경, 사용자에게 가는 결론" 은 거의 모든 작업이 여기에 해당되지 않나요?" (2026-12-19 12:06 +09:00, bb thread thr_aew387yw9c event 459)

"제가 거기서 강조하고자 하는 핵심은 "되돌리기 어려움" 이란 단순히 어떤 형식들이 아니라, 코드베이스 그 자체가 에이전트에게 가장 큰 input context라는 점입니다." (2026-12-19 12:10 +09:00, bb thread thr_aew387yw9c event 796)

"LGTM." (2026-12-19 12:13 +09:00, bb thread thr_aew387yw9c event 1035, answering the proposal that the Opus row mean a judgment no check can reject or work that first creates a pattern later agents will copy, with everything else Sonnet-level)

"poteto는 cross-model review에 동의하지 않는게 맞습니다. 그럼에도 cross-model approach 자체에 대해 부정하지는 않습니다. 예를 들면 arena 같은게 그렇습니다. 한계에 봉착한 느낌을 받으면 cross-model 리뷰나 arm 등은 좋은 방향이 된다고 저도 생각합니다." (2026-12-19 12:13 +09:00, bb thread thr_aew387yw9c event 1035)

"아뇨, 명시적으로 추가할 필요는 없다고 생각합니다, 예를 들어 pstack-mode에서 실제로 작업이 막히면 model이 스스로 이를 시작할 수 있을거라 기대해서 그렇습니다." (2026-12-19 12:18 +09:00, bb thread thr_aew387yw9c event 1424, answering whether the retry rules should add an explicit "stuck, so start a cross-model check or arena" trigger)

## Situation

The owner had expected that a task like the agy usage plugin, which an earlier session had started on the Opus row, was Sonnet-level. A short interview then settled the row boundary, the self-split rule, and the cross-model seat scope.

## Scope

How agents following the `worker-routing` skill place work on rows and start cross-model seats:

- Worker work defaults to the Sonnet-level row (`sonnet` `high` or `neon` `medium`), covering work on an existing codebase pattern that a check can reject (tests, a real run, a reproduction, or acceptance criteria in the brief), including debugging once reproduced, cross-component changes on existing structure, fixed-criteria reads and summaries, and reporting that work.
- The Opus-level row (`opus` `high` or `neon` `xhigh`) is only for a judgment no check can reject (design questions, memos, feasibility verdicts, deciding which review findings to fix, defer, or reject, or areas tests do not reach), or work that first creates a pattern later agents will copy (a new module boundary, directory layout, abstraction, convention, file format, persisted state, or public interface), because the codebase is an agent's largest input.
- The delegating session does not pre-split a task. It gives the unsplit task to a Sonnet-level worker with the rejecting check, and that worker starts any Opus-level piece itself on the Opus row using the skill's pace routing while finishing the rest.
- A cross-model seat is for a calling workflow that requires it (such as an arena judge) or a session that judges it needs a second model's view, with no explicit "stuck" trigger in the retry rules.

## Rules out

- Requiring the delegating session to pre-split mixed tasks before starting a worker.
- Treating debugging after reproduction, cross-component changes on existing structure, or reports of checkable work as Opus-level by default.
- Running a cross-model review after every worker by default.
- Adding an explicit "stuck" trigger to the retry rules to start a cross-model check or arena.
