# Phase 3A: Aviator engine authority and fencing

## Modes

`AVIATOR_ENGINE_MODE` accepts `api`, `worker`, or `off` and defaults to `api` in code. Both the API service and Aviator worker must have the same value. The Render Blueprint defaults both to `api`, preserving the API scheduler as authority while the new worker idles.

- `api`: API lifespan starts the existing round scheduler. The worker idles.
- `worker`: API lifespan starts only the Redis Pub/Sub fan-out listener needed by API-local WebSocket connections; it does not schedule rounds. The worker runs the existing round loop.
- `off`: neither API nor worker schedules rounds. Use only for maintenance.

To switch, set the API and worker environment values together and restart/redeploy both services. Redis lease ownership prevents simultaneous leaders during a staggered rollout. The old process may lead until it exits or its lease expires; the contender then acquires a higher epoch and resumes from the Redis round hash. `BETTING` resumes from `ends_ts`, `RUNNING` from `crash_ts`, and `CRASHED` from `crashed_ts`. The client event and snapshot contracts are unchanged.

## Lease and fencing

Redis atomically grants the lease and increments `aviator:leader:epoch`. Lease values include a random owner token and the epoch. Renew and release compare that value. Round creation, promotion, and crash Lua scripts validate the current lease value and epoch before changing state; each transition records the accepted epoch in the round hash and internal stream event. A stale owner cannot write after lease loss even if it continues executing. Bet, cancel, and cashout Lua files are unchanged.

The Phase 2B PostgreSQL epoch table was not reused. Aviator round state and its single-writer lease are Redis authoritative; checking a PostgreSQL row cannot be atomic with a Redis round transition, and adding a PostgreSQL round trip to leadership acquisition would make the scheduler depend on database availability. Redis `INCR` and Lua state checks keep epoch allocation and fencing in the same authority. The epoch key has no TTL, and acquisition repairs a missing/lower counter from the current round's stored epoch. A Redis restore that loses both the epoch key and round state cannot recover the previous epoch from this mechanism; Render Redis persistence/restore behavior and no-eviction configuration should be confirmed operationally.

## Latency result

No before/after measurements are reported. The Phase 1B definition requires p50/p95/p99 for the Redis Lua action boundary, 500 samples per action at concurrency 20, with 500 staging WebSocket clients. The repository's existing benchmark targets the legacy PostgreSQL path, and the Aviator load script measures WSS acknowledgements rather than isolated Lua duration. No staging Redis/API endpoint or credentials were available, so a comparable run could not be performed safely. The <35 ms target remains unverified for this phase.

## Rollback

1. Set `AVIATOR_ENGINE_MODE=api` on both services and restart them. The worker returns to standby; the API resumes scheduling from the current Redis round.
2. To pause scheduling, set both to `off`; do not delete Redis round or epoch keys.
3. Roll back the release if needed. Existing API mode remains the default. The fenced scripts require the updated engine and should be rolled back together with it; do not deploy an older scheduler alongside a new fenced worker.
