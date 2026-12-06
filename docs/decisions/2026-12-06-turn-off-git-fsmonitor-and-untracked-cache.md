# Turn off Git's file system monitor and untracked cache for every repository

## Owner's words

2026-12-06 20:00 +09:00, bb thread thr_fapn22fvui, message seq 2927:

> 2. 끄기는 합시다. 다만 지금과 같은 문제가 존재한다면 "수십만 개 파일이 있는 monorepo" 에서는 더더욱 문제가 될 것 같은데 정말 이 기능의 특장점 등이 뭐였을까 궁금합니다.

## Situation

`setup/git/shared.gitconfig` set `core.fsmonitor = true` and `core.untrackedCache = true` for every repository on the machine. An agent had added them, and the owner had never chosen them. During work in the contest-automation repository, `git status` once reported a worktree as clean while it held an unstaged edit, so a landing script let the edit through, and `git add` twice missed new files. A test suite there slowed under load because each test fixture repository started its own monitor daemon, and 76 `fsmonitor--daemon` processes were running on the Mac. In that repository, with 7,196 tracked files, `git status` took 0.57, 0.29 and 0.02 seconds with the monitor and 0.04, 0.02 and 0.02 seconds with both settings off. A 2024 report on the Git mailing list describes the same pair of settings giving an inaccurate `git status` that misses an untracked file. The owner was answering an agent's recommendation to turn both off and enable them only in a large repository after measuring.

## Scope

The shared Git configuration that `setup/` installs for every repository. A single repository may still turn either setting on in its own config after measuring there.

## Rules out

Turning either setting on for every repository by default.
