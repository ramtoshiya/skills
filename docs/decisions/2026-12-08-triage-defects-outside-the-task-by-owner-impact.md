# An agent fixes or drops a defect outside its task by itself, and holds a draft only when the owner's choice matters

Supersedes: [A defect found outside the task becomes a held draft thread, not only a note in the reply](2026-12-06-draft-a-thread-for-defects-outside-the-task.md)

## Owner's words

"open item을 draft thread로 만드는 동작이 조금 무책임하게 느껴집니다. 다만 제가 아직 agent와 이 방식으로의 작업이 익숙하지 않아 이렇게 느끼는 걸지도 모르므로, 타협점을 찾아보는 방향으로 대화를 전개해봅시다. 지금까지 draft로 생성된 스레드들을 파악하고 아래 질문들부터 시작해봅시다. - 제 선택의 영향이 작은 작업은 굳이 draft로 남기는게 아니라, 스스로 판단해서 필요하다면 진행하고 필요하지 않다면 파기하는게 더 올바른 방향일 것 같습니다." (2026-12-08 00:22 +09:00, bb thread thr_ri8ebqtwdi, first message)

"1 y" (2026-12-08 00:29 +09:00, bb thread thr_ri8ebqtwdi, second message), answering the agent's question whether a visible bug fix, such as axis labels that overlap on an iPad, may be fixed without a draft.

## Situation

Under the earlier decision, bb threads created 23 held drafts in about two days. The owner sent 16, deleted 4 unsent, one of them a duplicate that two threads drafted for the same defect in the same minute, and left 3 waiting, the oldest for a day and a half. Nine of the sent drafts finished without a follow-up message. The agent proposed three outcomes: drop a defect that does not reproduce, does not matter, or is already handled elsewhere; fix the rest through a worker that reports back to the thread that found it; hold a draft only when the owner's choice matters.

## Scope

Defects that an agent in a bb thread finds outside its task. The owner's choice matters for a product trade-off, removing a feature, a step that needs the owner's hands, a change to a fork the owner prefers not to touch, and work that needs authorization the task lacks. A visible bug with no trade-off is fixed without a draft.

## Rules out

- A held draft for a defect whose fix needs no choice from the owner.
- Ending a reply with only a description of an out-of-scope defect, without fixing, dropping, or drafting it.
