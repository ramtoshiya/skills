# Mail carries its send time, and steers into a working recipient's turn instead of waiting in a queue

## Owner's words

Both in bb thread thr_h42v2g4shu, first message, 2026-12-17 00:02 +09:00.

- "1. mail에 자동으로 발신시각이 달리게 합시다. 즉 agent가 뒤늦게 mail을 확인해도 그게 언제 온 mail인지 알게 합시다."
- "2. agent가 작업 중이라면 queue에 넣는게 아니라 곧바로 steer하게 합시다."

## Situation

`bb mail send` without `--wake` queued a message even when the recipient was in a turn, and delivered it after that turn ended by starting another one. The message text did not say when it was sent.

## Scope

How the mail plugin delivers a message and what the recipient reads. Every mail message carries the time it was sent. A message to a working thread joins its running turn.

## Rules out

Holding mail for a working recipient until its turn ends.
