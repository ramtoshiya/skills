# Handle 5-hour quota limits bidirectionally to preserve prompt cache cost

Relations: extends [Workers run on Claude or Gemini Neon, with the side picked by usage pace](2026-12-19-route-workers-to-claude-or-gemini-neon-by-usage-pace.md) to cover 5-hour limits on both Claude and Gemini. Refines [Quota projections never make agents stop or hold work](2026-11-29-quota-projections-never-stop-work.md): projections still never stop or hold healthy work, and only after an actual 5-hour limit error stops a worker past 30 minutes do both sides' weekly projections choose between waiting and handing off to protect a side projected to run out.

## Owner's words

On 2026-12-19 13:46 +09:00 (bb thread thr_8vi3p7qx76 seq 1):

"- FYI 5시간 리밋은 claude에서도 재등장할 예정입니다 (claude 구독을 다운그레이드할 예정입니다). 즉 양방향으로 동작하게 설계되야 합니다."

"- 우선순위는 \"저렴하게\" > \"빠르게\" 입니다.
  저렴하게의 초점은 token cache입니다. 예를 들어 5h limit이 1시간 안에 풀리는 상황에서는, 다른 모델으로 넘어가버리면 이전 모델의 토큰 캐시를 사용하지 못하므로 손해입니다."

On 2026-12-19 17:31 +09:00 (bb thread thr_8vi3p7qx76 seq 669):

"S3: LGTM
S6: 예상 작업 시간을 pace와 비교하는건 어떤가요?
S4: 이것도 양쪽의 Weekly pace를 고려하는건 어떤가요?"

On 2026-12-19 17:35 +09:00 (bb thread thr_8vi3p7qx76 seq 752):

"1: 이거 S3과 같이 30m으로 통일합시다.
2: \"BB `provider-retry`가 Antigravity를 아직 자동 재개하지 못하므로\" -> 아뇨 자동 재개하게 하는게 토큰도 아끼고 큰 그림에서 맞는 방향입니다. `provider-retry` 가 우리 플러그인이 아니라면 우리가 만든 antigravity plugin에 이 기능을 만들어 넣으면 될 것 같습니다."

## Situation

`worker-routing` and `quota-pace.py` read only weekly quota windows and immediately handed off every usage-limit error to the opposite side. That wasted warm prompt caches when a 5-hour limit reset soon, ignored 5-hour saturation when launching new workers, and assumed only Gemini had a 5-hour limit even though the owner plans to downgrade the Claude subscription where 5-hour session limits reappear.

Live tests in BB ACP showed that Claude Code BB threads all use the 1-hour cache TTL (`ephemeral_5m_input_tokens = 0`), while Antigravity Gemini 4 implicit SSD caching is best-effort (`gemini-4-neon-medium` 97.8% hit after 3h09m, `gemini-4-neon-xhigh` 0% miss after 3h21m, `gemini-helium-medium` 0% miss after 4h08m). Antigravity quota-limit errors print `Resets in XhYmZs.` and BB's `provider-retry` plugin did not automatically resume Antigravity threads.

## Scope

How `worker-routing` and `quota-pace.py` handle 5-hour quota limits on both `claude` and `gemini`, and which plugin resumes threads stopped by a short limit:

- Use a unified 30-minute (0.5-hour) threshold for the running-worker wait cutoff, the cold-start soon-reset exception, and the default expected work horizon for cold-start 5-hour pace checks.
- On cold start, project each side's 5-hour usage over `min(work_hours, reset_in)` when reset is more than 30 minutes away, and prefer an eligible side not projected to hit 100%. Never return no side from a projection alone.
- When a running non-urgent worker hits a 5-hour limit, wait on the same side when reset is within 30 minutes to keep the warm prompt cache. When reset exceeds 30 minutes, compare both sides' weekly projections to hand off when the opposite side fits, wait when only the current side fits, and choose the lower weekly projection when both run out.
- Urgent work still overrides for speed and moves to Claude.
- Handle automatic resume of short-limited Antigravity threads in `agy-usage`, matching `provider-retry` on Claude Code.

## Rules out

- Handing off a running non-urgent worker whose 5-hour limit resets within 30 minutes.
- Avoiding a side for a new worker solely because its 5-hour usage is high when its reset is within 30 minutes.
- Stopping or holding work solely from a 5-hour or weekly quota projection when all eligible sides are projected saturated.
- Designing 5-hour limit handling for only Gemini or only Claude.
