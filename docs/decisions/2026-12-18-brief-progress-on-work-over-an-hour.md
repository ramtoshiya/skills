# Agents brief progress at intervals on any task expected to take over an hour

## Owner's words

In bb thread thr_fqhvta9p3n, first message, 2026-12-18 19:30 +09:00.

> 1시간 이상 소요가 예상되는 작업은 진행 상황을 적절한 타이밍마다 브리핑하게 하세요. 이건 단순히 작업 확인 뿐만 아니라, 토큰 cache read 비용 관점에서의 요구이기도 합니다. 이번 작업, 이번 프로젝트 뿐만 아니라 모든 타입의 태스크에 적용하고 싶습니다.

## Situation

A coordinator thread in another project had started workers that each launched a background measurement and ended their turn. Each worker then stayed silent for one to two hours until its job finished, and the coordinator's only message meanwhile was that it was waiting. Nobody could tell whether a job was progressing or how long it had left. A thread that wakes after more than an hour also finds its prompt cache expired and pays to write the whole conversation into the cache again.

## Scope

Every task of every type, in every project, that an agent expects to take more than an hour, including time spent waiting on background jobs and workers.

## Rules out

Ending a turn to wait on a long job or worker with no scheduled wake-up before the cache expires. Polling more often than the briefing interval.
