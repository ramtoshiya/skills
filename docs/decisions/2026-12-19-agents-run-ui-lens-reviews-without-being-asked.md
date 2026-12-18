# Agents run UI lens reviews on every web UI change without being asked, and findings block finishing

## Owner's words

In bb thread thr_5c7vjfzs5j, message 1025, 2026-12-19 02:37 +09:00, answering how agents should stop missing UI guidance:

> (a) 가 작업 속도를 늦춘다는 점에는 공감하지만, (b) 에서 "큰" 의 기준이 뭔지 애매해집니다. 우선 제 스탠스를 말하자면 인간이 관여하지 않고 agent가 직접 호출하기를 원합니다. 예를 들면 comment-sicko가 등장하는 케이스처럼요.
>
> 애초에 이런 비평이 작업 후에 이루어져야 하는지, 아니면 작업 전이나 둘 다에 이루어져야 하는지도 조금 의문입니다. 스킬에 따라 다를지도 모르겠습니다.

Message 1697, 2026-12-19 02:58 +09:00:

> 우선 impeccable은 이 repo에만 국소적으로 설치된 플러그인이라는 점을 알기 바랍니다. 나머지는 ramtoshiya skills쪽 플러그인에 들어가도 상관 없어보입니다.
> 또한 land가 얼마나 느려지는지 & worker 비용이 얼마나 추가되는지 아직 모르니까, 일단 (a) blocking 방향으로 진행해봅시다. comment sicko는 그다지 거슬릴 정도로 느리지 않았습니다.

Messages 1912 and 1928, 2026-12-19 03:03 and 03:04 +09:00, after an agent planned to put the trigger into pstack-mode and to make it reach Codex workers:

> 아니 ui lens는 pstack이 아닌데 pstack mode에 왜 넣습니까. 내가 그러라 했어요?

> 그리고 codex는 안 쓴지 한참 됐는데 왜 자꾸 찾습니까?

## Situation

An audit of a web app against Modern Web Guidance found 79 gaps that no agent had caught while building it, such as information shown only in a hover `title`, three hand-made overlay mechanisms, and low-contrast color tokens. The guidance existed as installed skills, but agents consulted it only when a person asked. The agent offered two options: (a) a review that blocks landing, or (b) a review only for "big" UI changes. The owner pointed at pstack-mode's comment review, where a script decides whether a reviewer starts and the agent starts it on its own.

## Scope

Every web UI change by an agent in Claude Code, in every repository. The Modern Web Guidance and Emil Kowalski lenses, the script that picks lenses from the diff, and the hooks that make agents run them live in the `ramtoshiya` plugin. A lens that a repository's own plugin provides, such as Impeccable, lives in that repository's configuration. Findings block the session from finishing, and block the repository's landing command where it has one, until each is fixed or rejected with a reason. The blocking stays until the owner weighs the measured landing delay and reviewer cost.

## Rules out

Asking a person whether a change is big enough for a review. Putting the lenses or their trigger into pstack-mode. Building the trigger to reach Codex or claudex workers.
