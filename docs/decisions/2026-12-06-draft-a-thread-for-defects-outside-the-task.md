# A defect found outside the task becomes a held draft thread, not only a note in the reply

## Owner's words

"앞으로 이렇게 "문제가 없는 것은 아니라서 알려드립니다" 계열은 말만 하는게 아니라 thread를 draft로만 만들어서 저한테 알려주는 식으로 합시다. 이건 fire-and-forget으로 만들어서 해당 thread가 매번 기억하지 않게 하길 바랍니다." (2026-12-06 20:13 +09:00, bb thread thr_cbrbk2mskz, first message)

## Situation

A bb thread working on another task saw this repository's `npm test` fail once and pass on rerun. The shared preferences then said to fix such a check inside the task and otherwise report it, so the thread ended its reply with "이 작업 범위 밖이라 고치지 않았습니다. 다시 통과했다고 해서 문제가 없는 것은 아니라서 알려 드립니다." The owner had to copy that note into a new thread to get the defect fixed.

## Scope

Defects that an agent in a bb thread finds and does not fix because they fall outside its task. The agent creates a held draft thread with a self-contained brief and gives the owner its link. Sending the draft is the owner's approval. The draft has no parent, and the thread that created it does not track it afterwards.

## Rules out

- Ending a reply with only a description of an out-of-scope defect.
- Starting the fix without the owner's approval, such as a `bb nest spawn` worker or sending the draft yourself.
- Keeping the draft as a child the creating thread must follow up on.
