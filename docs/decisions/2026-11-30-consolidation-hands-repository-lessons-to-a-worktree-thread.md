# Memory consolidation hands repository lessons to a worktree thread in that repository instead of committing there itself

## Owner's words

"정리 작업이 다른 저장소에 직접 commit해도 될까요: 본인이 직접 하지 않고 bb 스레드를 그 저장소에 워크트리와 함께 만들면 된다고 생각합니다." (2026-11-30 14:56 +09:00, bb thread thr_ewwptt8d3d, msg 487)

## Situation

The learned skill `contest-automation-dev` held about 16 KB of contest-automation commands, pitfalls and game facts in the Hermes learning store, which has no Git history. Session agents had created it and patched it 38 times in six days, because the session start instructions offered only the store's memory and skills as places for a lesson. The agent proposed that a lesson that holds only inside one repository go into that repository, and asked whether the daily consolidation thread may commit to other repositories. The owner answered with the words above. The first part of the quote repeats the agent's question.

## Scope

How the daily Hermes memory consolidation moves lessons that hold only inside one repository out of the learning store.

## Rules out

- The consolidation thread editing or committing to another repository in its own checkout.
