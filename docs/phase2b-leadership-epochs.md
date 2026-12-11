# Phase 2B lottery and cricket leadership fencing

## What is fenced

The migration seeds one `lottery` row and one `cricket` row at epoch 0 with no holder. Each advisory-lock acquisition increments its durable `leadership_epochs.epoch` and stores a fresh `holder_id` in the same PostgreSQL transaction. The worker keeps `(role, holder_id, epoch)` in its in-memory lease. With `EPOCH_ENFORCEMENT_ENABLED=true`, every worker write transaction locks and verifies that row before making the domain change; the row lock remains held until that transaction commits or rolls back. A replacement leader cannot advance the epoch past a transaction that has already passed its check, and any subsequent stale transaction fails with `StaleLeadershipEpochError`, rollback, a counter metric, an error log, and a Sentry exception event.

The epoch row is the fence; the advisory lock still elects one active scheduler. Epoch changes are counted in `sat_leadership_epoch_changes_lottery_total` and `sat_leadership_epoch_changes_cricket_total`. Stale write aborts are counted by role as well. The metrics are exposed through the existing worker metrics endpoint; Redis-backed counters are durable across process restarts as long as Redis retains its data.

## Write paths and non-worker callers

- Lottery worker: `LotteryService.tick(..., leadership=lease)` passes the lease to period creation, sealing, and settlement. Settlement verifies after locking the period and before generating/storing the result or settling bets. The verification and domain writes share the same session transaction through its commit.
- Protected lottery tick: it competes for the same lottery advisory lock and receives a lottery lease, so it is fenced exactly like the worker while it holds that lock.
- Lottery lazy settlement from API reads: it remains a non-worker path without a lease. It locks the period row before checking status and settling. A worker uses the same period row lock. Under PostgreSQL `READ COMMITTED`, one transaction proceeds; the other sees the committed `SETTLED` state and returns without a second settlement. Lazy creation/sealing of the current period also locks that period row. This path is not allowed to bypass the period lock.
- Cricket worker: its sync-slot claim, each mapped-match write (including market/bet settlement), and each vanished-match refresh verify the lease inside the transaction that commits those writes. Provider HTTP requests remain outside DB transactions; therefore the epoch is rechecked after the fetch, immediately before applying each match.
- Admin cricket `/sync` remains a non-worker path with no epoch lease. It is serialized by the existing atomic provider-slot claim and per-match row locks. Each per-match settlement locks its match row and pending bets; the worker uses those same row locks. Either transaction sees the other's committed state before applying settlement, preventing double-settlement. A provider response fetched before a competing update may still be stale input for the next transaction; the endpoint remains an administrative/manual operation and should not be used concurrently with scheduled sync during rollout.

The fencing flag is intentionally off by default. With enforcement off, old writes and settlement behavior remain in effect, while epoch rows still advance on leader acquisitions. Enable only after the migration is applied and all lottery/cricket workers and API instances are running code that passes leases.

## Rollout

1. Deploy the additive migration first; do not enable enforcement yet.
2. Deploy updated API, lottery, and cricket worker images with `EPOCH_ENFORCEMENT_ENABLED=false`. Confirm both roles have epoch rows and worker logs show increasing epoch values on restarts/takeovers.
3. Check metrics for epoch changes and ensure no stale abort counter growth during normal operation.
4. Set `EPOCH_ENFORCEMENT_ENABLED=true` on the API, lottery worker, and cricket worker environment groups, then deploy/restart all three service types. The API setting is needed for the protected lottery tick route.
5. Verify a lottery settlement and a cricket provider sync in staging; confirm current leaders continue and stale-epoch aborts are reported if a test deliberately uses an old lease.

To disable, set the flag false for all three service types and restart/redeploy them. This restores pre-fence write behavior but keeps durable epochs incrementing. Normal application rollback leaves the table in place. A schema downgrade requires stopping API tick/admin sync and both workers, confirming no transactions are active, then downgrading; it deletes the current epoch rows and should be reserved for a controlled schema rollback.

## Operational caveats

The epoch check protects only transactions that pass a lease. Non-worker callers are safe through the row locks and atomic sync claim described above, not through the fencing epoch. This relies on PostgreSQL row-lock semantics in production; SQLite does not enforce `SELECT FOR UPDATE`. Do not move a settlement write or commit outside the checked transaction. A Redis counter loss resets the metric series but does not reset the PostgreSQL epoch, which remains authoritative.
