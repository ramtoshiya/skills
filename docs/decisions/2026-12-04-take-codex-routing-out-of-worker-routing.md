# Codex routing leaves worker-routing after the GPT subscription ended

Relations: applies [Setups fit the current subscription tier](2026-11-27-fit-setups-to-current-subscription-tier.md) to worker routing. [Quota projections never make agents stop or hold work](2026-11-29-quota-projections-never-stop-work.md) stays in force, although no side is left to choose.

## Owner's words

"gpt subscription을 해약했습니다. worker-routing 의 codex routing 내용들을 삭제하거나 reference 등으로 옮겨둡시다." (2026-12-04 16:41 +09:00, bb thread thr_rsdjbzvqxi message 32, the opening message)

## Situation

The `worker-routing` skill could start Sonnet and Opus level work on GPT Terra and Sol through `claudex`, chose between Claude and the Codex account from weekly quota readings with `quota-pace.py`, and gave seats outside the Claude family to GPT. The GPT subscription behind that account was then cancelled.

## Scope

The Codex and GPT routing in the `worker-routing` skill and the code that exists only for it. The owner left the choice between deleting the text and keeping it as a reference to the agent.
