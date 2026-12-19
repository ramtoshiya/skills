# Workers run on Claude or Gemini Neon, with the side picked by usage pace

Relations: narrows [Codex is not used](2026-12-19-codex-is-not-used.md), whose scope said workers run on Claude. Workers now run on Claude or on Gemini Neon through Antigravity, and Codex, GPT and `claudex` stay unused. It brings back the side choice by weekly usage pace that [Codex routing leaves worker-routing after the GPT subscription ended](2026-12-04-take-codex-routing-out-of-worker-routing.md) removed, for Claude and Gemini. [Quota projections never make agents stop or hold work](2026-11-29-quota-projections-never-stop-work.md) still governs how a projection may affect work.

## Owner's words

"claude usage가 너무 많이 소모되기도 했고 gemini neon의 성능도 테스트해보고 싶어서 opus급에 neon을 두고 싶습니다. sonnet급은 hydrogen or sonnet을 선택하게 하고, opus는 cross-model check 등에서만 사용하게 합시다." (2026-12-19 11:41 +09:00, bb thread thr_2kubehdqve event 656, part of a longer reply about the Antigravity setup)

The owner then replaced the rows of that message (2026-12-19 11:55 +09:00, bb thread thr_2kubehdqve event 1341):

"이렇게 해봅시다.

| 행 | 지금 | 변경 후 |
| --- | --- | --- |
| 읽기·분류·요약, 고정 기준 작업, 한 컴포넌트 안의 구현 | Claude `sonnet high` | Neon medium 또는 sonnet high |
| 설계·디버깅·보안·리뷰 재현·사용자에게 가는 결론 | Claude `opus high` | Neon xhigh 또는 opus high |
| cross-model check 등 | 실행 불가, fallback 사용 | 반대 모델. 체크 자체의 난이도에 따라 sonnet급 또는 opus급의 반대 모델을 선택 |
| 긴급 | `opus`가 `fable`로 승격 | claude fable (no gemini model) |

모델 선택은 이전에 codex를 사용했던 당시 usage pace를 고려했던 것을 재활용하는 방향을 따르고 싶습니다."

## Situation

The owner had just subscribed to Google AI, which gave access to Gemini Neon, and bb had just gained the `acp-antigravity` provider for Antigravity. Claude's weekly usage stood at 89 percent with five days left before its reset. Every worker ran on Claude, and no cross-model seat could run, so workflows used their fallbacks. The owner wanted to save Claude usage and to test how Gemini Neon performs.

## Scope

Which model and side every worker that the `worker-routing` skill places runs on: the Sonnet-level row runs on Neon at medium effort or Sonnet at high effort, the Opus-level row on Neon at xhigh effort or Opus at high effort, and weekly usage pace picks between Claude and Gemini as it once picked between Claude and Codex. A cross-model check runs on the side opposite to the work it checks, at the row its own difficulty needs. Urgent work runs on Claude, with Fable for the Opus-level row.

## Rules out

- Starting an urgent worker on a Gemini model.
- Filling a cross-model seat with a model from the side that produced the work.
