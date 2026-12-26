# Phase 5A managed workers and producer rollout

## Services and connection budget

Render runs the API (2 instances), WebSocket gateway (2), lottery worker (2), cricket worker (1), outbox relay (1), and Aviator worker (1) as separate processes. Each has a separate environment group where applicable; secrets remain `sync: false`. Worker entry points handle SIGTERM/SIGINT, stop polling, release leadership, close Redis/WebSocket resources, and dispose database engines. A Redis-backed `worker_up` gauge with a 90-second TTL is available through the existing worker metrics endpoint; Render's process health is also reflected by its worker service state and structured startup/error logs.

The Render API and Aviator worker groups both use `AVIATOR_ENGINE_MODE=worker`: the API remains a subscriber and the dedicated worker runs the engine. The Redis lease remains the final single-leader guard during restarts. To roll back, stop the Aviator worker service and set the API group to `AVIATOR_ENGINE_MODE=api`; to pause Aviator entirely, set both to `off`.

| Service | Instances | Per process pool + overflow | Maximum |
|---|---:|---:|---:|
| API | 2 | 3 + 1 | 8 |
| WebSocket gateway | 2 | 2 + 0 | 4 |
| Lottery worker | 2 | 1 + 0 | 2 |
| Cricket worker | 1 | 2 + 1 | 3 |
| Outbox relay | 1 | 1 + 0 | 1 |
| Aviator worker | 1 | 2 + 0 | 2 |
| Aviator wallet repair | 2 | 2 + 0 | 4 |
| Four cron jobs | 4 | 1 + 0 | 4 |
| **Application maximum** | | | **28** |
| One migration connection during deploy | | | **1** |
| **Peak including migration** | | | **29 / 30** |

One connection remains below the supplied Postgres plan cap of 30. This assumes no other applications or operators use this database during deploy; reserve their connections separately. Worker pool sizes are intentionally small, and the gateway pool was set explicitly so config defaults cannot silently consume five connections per process.

## Lottery lease and epoch fencing

The API never runs the lottery round loop. Two Lottery worker replicas contend for a renewable Redis lease; the lease holder increments the durable PostgreSQL lottery epoch before ticking. Period creation, sealing, and settlement verify and lock that epoch in the same transaction as their writes. If a process loses its Redis lease, it stops ticking and publishing. Current period snapshots are stored in Redis, and settlement results use the transactional outbox plus Redis WebSocket fan-out.

## Cricket epoch enforcement

Cricket worker write paths use a PostgreSQL advisory-lock lease and durable monotonically increasing epoch. When `EPOCH_ENFORCEMENT_ENABLED=true`, each state-changing transaction verifies and locks its durable epoch row before commit. Stale writes roll back and emit a counter, log, and Sentry event. The production Lottery API and worker now have enforcement enabled; Cricket enforcement remains a separate rollout.

1. Apply the additive Phase 2B migration before enabling Cricket epoch enforcement.
2. Deploy the Cricket API and worker with enforcement false; verify epoch changes on restart and takeover.
3. Enable enforcement for the Cricket API and worker together after staging succeeds.
4. Roll back Cricket enforcement by setting its API and worker flags false and restarting. Keep the epoch table.

Two Cricket scheduler copies may run, but one PostgreSQL advisory lock elects a leader. Settlement row locks/idempotent state transitions serialize domain writes; the epoch rejects a former leader after lock loss. The outbox relay uses `FOR UPDATE SKIP LOCKED`; duplicate Pub/Sub delivery remains possible by design.

## Outbox producer switches

`OUTBOX_ENABLED` remains the legacy lottery master switch. `OUTBOX_LOTTERY_SETTLEMENT_ENABLED` optionally overrides it; unset means legacy behavior. `OUTBOX_CRICKET_SETTLEMENT_ENABLED` and `OUTBOX_WALLET_STATUS_ENABLED` default false. Configure each producer switch on every process that can originate that event. Disabled switches keep their existing direct publish behavior. Events are inserted in the same database transaction as the settlement/status change. The relay adds the outbox `eventId` to the WebSocket message. The browser WebSocket service suppresses a repeated event ID within a 2,000-event in-memory window; delivery remains at least once across reconnects/restarts.

Enable one event family at a time in staging: lottery result, cricket settlement balance update, then simulated payment status. Confirm the outbox row, relay backlog/age/failed metrics, and a client receipt before enabling that family in production. Roll back that family by disabling its producer switch and redeploying; keep pending outbox rows and the schema for later review. A publish followed by relay crash can still yield a duplicate, so clients must retain dedupe behavior.

## Provider timeout and retry

Cricket claims its shared provider cooldown before making HTTP calls. HTTP has an 8-second total timeout and 4-second connect timeout. A provider timeout leaves the slot timestamp in place, so another worker cannot immediately hammer the provider; the loop retries at the returned cooldown, or the configured worker interval after an error. A later sync re-fetches current state and only applies it under the match row lock and current epoch.

## Bounded maintenance commands

These read-only commands are not scheduled in Phase 5A:

```text
python -m app.workers.maintenance wallet-reconciliation --limit 100 --timeout-seconds 30
python -m app.workers.maintenance market-report --since 2026-01-01T00:00:00 --until 2026-02-01T00:00:00 --timeout-seconds 30
```

Wallet reconciliation caps wallets at 1,000 and uses a database statement timeout (1–300 seconds); market reporting is limited by the requested date range and the same statement timeout. Both only report and are safe to rerun. No cron, Render job, or Vercel schedule is added.

## Scope and verification notes

No payout calculation or crash logic is changed. The WebSocket gateway and API remain independent of these worker processes. Production connection usage, Render secret values, Sentry delivery, and real provider retry timing require staging/production credentials and cannot be established by local tests alone.
