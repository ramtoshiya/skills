# The repository's bb dependence moves behind a tool-neutral contract first, and its tool-neutral part works without bb

Relations: [Agents avoid forking large, actively developed repositories, bb and T3 Code included](2026-12-09-avoid-forking-large-active-repositories.md) was said in the same conversation and limits how the owner's own tool can be built.

## Owner's words

All in bb thread thr_9gmqbhtzet on 2026-12-09, +09:00. In this conversation "tool" means an interface above the agent CLIs, such as bb, Paseo, or T3 Code.

- "현재 이 레포 및 우리 개발 구조는 툴, 예를 들어 bb에 크게 의존하고 있습니다. 이 의존을 약간 플러그인같은 형식으로 분리하고자 합니다." and "궁극적으로는 bb, paseo, t3 code도 아닌 나만의 툴을 만들고자 합니다." (13:13, the opening message)
- "Q1: D>B>A>>C 모두." (13:26)
- "q7: a. 이렇게 생각하면 지금의 레포를 나누는 것도 방향이 맞을지도 모르겠습니다." (13:41)
- "Q10': b." (14:47)

## Situation

The agent had measured where the repository depends on bb: eleven bb plugins, the instructions that bb adds to every thread, and about thirty other files that name bb commands. It then asked three questions with lettered options.

- Q1 asked why to separate the dependence. A was less rework at the next tool change. B was a boundary that the owner's own tool can plug into. C was using several tools at once. D was letting other people use this public repository with another tool.
- Q7 asked how far such a person must get. Option a was installing and using the hooks, skills, and preferences without bb. Option b was also reproducing the worker, mail, and draft flows in their own tool.
- Q10' asked what to do first. Option a was building the owner's own tool from the process that runs agent sessions upward. Option b was defining tool-neutral verbs in this repository first, with the bb implementation as the first adapter and the owner's tool implementing the same contract later.

## Scope

How this repository arranges what depends on bb, and the order of that work against the owner's own tool. The owner ranked the reasons, set the bar for other people at option a of Q7, and chose option b of Q10'. The owner raised splitting the repository as a possibility and did not decide it. The verbs of the contract and the form it takes were not decided in these messages.

## Rules out

Starting the owner's own tool before the contract exists. Requiring that another person's tool reproduce the worker, mail, and draft flows.
