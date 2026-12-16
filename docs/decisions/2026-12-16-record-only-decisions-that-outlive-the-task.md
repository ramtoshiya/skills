# Owner decision records hold only decisions that govern work after the current task, not choices that steer one task

## Owner's words

"https://192.168.0.22:38886/projects/proj_n2z8avreid/threads/thr_iuanpm7yze#msg=3950 에서 /ramtoshiya:owner-decisions 가 단순 작업 일지처럼 쓰이는 느낌을 받았는데, 제 기분탓인건지 어떤지 우선 의견을 공유해보고 싶습니다." (2026-12-16 19:52 +09:00, bb thread thr_zcg5d7jgt9, first message)

"LGTM, pstack-mode:mode 방향대로 진행하세요" (2026-12-16 19:55 +09:00, bb thread thr_zcg5d7jgt9, second message), answering the agent's proposal to record only decisions that bind work after the current task, to stop recording a decision before briefing work on it, and to consolidate the existing step records in the repository where the owner noticed the problem.

## Situation

One repository held 283 records written over four weeks, up to 40 in one day, and only 7 of them superseded another. Many recorded the owner's answer to an agent's question about the next experiment step. One record's only quoted words were "해보세요", approving an arm that failed the same day. That record stayed active and its topic page still cited it. A step rule recorded as permanent ("change one thing at a time") then needed a new record each time the experiment changed direction, and the agent held a worker launch until the newest one was written. The skill's trigger, "makes, changes, or confirms a decision", treated every answer to an agent's question as a decision.

## Scope

What `owner-decisions` and the shared preferences treat as a decision. A record holds a decision that binds the repository's work after the current task ends, such as a product behavior, a constraint, or a method that later tasks follow. A choice that steers only the current task, such as which option or experiment to try next or an approval of the agent's plan, stays in the conversation. It gets a record only when it changes an existing record.

## Rules out

- A record for each step of a task.
- Holding work on a task until a record of its step is written.
