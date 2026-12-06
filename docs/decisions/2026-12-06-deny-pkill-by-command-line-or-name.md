# The shell guard denies pkill by command line or exact name

## Owner's words

"`-f` 막는게 좋아보입니다. `-x` 는 어떤가요? 마찬가지라면 같이 작업 진행합시다." (2026-12-06 19:58 +09:00, bb thread thr_gn3dw6fwes, event 688)

## Situation

An agent in another repository ran `pkill -f "tools/check"` to stop its own commit hook. The pattern matched every `./check` process on the Mac, so other agents' commit and land checks died with exit 1 and no failing test line. The shell guard already denied `pkill` with more than one pattern, and it left a broad single pattern open because no such incident had been seen. A scan of the Claude Code and Codex session records after the guard went live found about 40 `pkill` commands with a pattern that other sessions could match, among them `-x yes` four times and `-f` on names shared by every worktree.

The owner asked whether `-x` has the same problem as `-f`. It does, because `-x` selects every process with that exact name on the Mac, and every session runs as the same user.

## Scope

`pkill` commands that the shell guard checks, with `-f` or `-x` and at least one pattern. `pgrep`, `killall`, and a `pkill` pattern given without `-f` or `-x` are not part of the decision.

## Rules out

- Judging how broad a single `-f` pattern is. Every pattern that selects by command line or name can match another session's process.
- Using `-U` to separate sessions.
