# Agents start pstack mode for implementation from the brief's first line, not from PSTACK_MODE

## Owner's words

"직접적인 구현에는 `/pstack-mode:mode` 를 매번 제가 추가해 실행하고 있습니다. 이 판단도 agent가 스스로 진행하면 좋겠습니다." (2026-12-08 00:22 +09:00, bb thread thr_ri8ebqtwdi, first message)

"2 B only. 모든 스레드에 PSTACK_MODE=1 을 넣으면 일부 인터뷰 세션 (예를 들면 지금 세션도 마찬가지) 도 불필요한 컨텍스트 및 토큰을 낭비하게 됩니다." (2026-12-08 00:29 +09:00, bb thread thr_ri8ebqtwdi, second message)

## Situation

The owner typed `/pstack-mode:mode` before 13 of the 16 held drafts they sent, and before 22 of 30 new contest-automation threads. An agent cannot start the mode itself: the mode skill disallows model invocation, and the activation hook reads only user messages. The agent offered two routes: A, setting `PSTACK_MODE=1` in a repository's Claude settings so every session there starts in the mode, and B, putting `/pstack-mode:mode` on the first line of the brief of every worker or draft that implements, so a conversation thread hands its implementation to such a worker. A worker started with `bb nest spawn` and that first line was shown to receive the mode.

## Scope

Briefs of `bb nest spawn` workers and held drafts whose work changes code, tests, or configuration.

## Rules out

- `PSTACK_MODE=1` in any repository's settings, because interview and conversation sessions would load the mode for nothing.
