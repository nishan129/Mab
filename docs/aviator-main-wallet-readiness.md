# Aviator main wallet production readiness

Fill each result cell with `PASS` or `FAIL`, evidence link, and date. Production enablement requires every gate to pass.

| Gate | Pass / fail | Evidence / notes |
|---|---|---|
| PostgreSQL Aviator integration suite ran against deployed-version PostgreSQL; no tests skipped |  |  |
| Redis Lua integration suite ran against isolated test Redis; no tests skipped |  |  |
| Staging chaos: kill API after debit; repair registers or safely refunds exactly once |  |  |
| Staging chaos: kill API after cancel; repair refunds exactly once |  |  |
| Staging chaos: PostgreSQL unavailable after cashout decision; credit repairs exactly once |  |  |
| Staging chaos: two repair workers run concurrently; no duplicate ledger effect |  |  |
| Staging chaos: Redis restart; actions fail closed until stream continuity is verified |  |  |
| Reconciliation after drills reports zero unexplained mismatches |  |  |
| Redis persistence, retention, memory policy, and restore procedure confirmed on deployed service |  |  |
| PostgreSQL backup and restore confirmed on deployed service |  |  |
| Alerts imported, tested, and owner assigned to staffed on-call |  |  |
| Staging runbook completed and signed off |  |  |

## Latency target definition

Keep the Redis Lua boundary target at p95 ≤ 35 ms, measured from entry to return of the Redis Lua action call. Report separately by bet/cancel/cashout and legacy/main. Full action latency is measured from API action handler entry through committed database work and response construction, before WebSocket acknowledgement; report p50/p95/p99 separately by action and mode. Establish and record a staging baseline and an explicit full-action p95 target before production approval; the 35 ms Redis-only target does not define full-action latency. Do not remove safety checks to meet either target.

## Staging then production

1. Deploy the W3 migrations, API, projection worker, and wallet repair worker with wallet mode `legacy`; verify health, stream anchor, alerts, and backup/restore evidence.
2. Complete all staging checklist rows and enable `main` in staging. Watch repair backlog and oldest age, decision gaps, stream health, wallet/ledger reconciliation, and latency split by mode/action.
3. Keep staging on main through the agreed observation window and reconcile to zero unexplained mismatches after chaos drills.
4. Schedule production activation with Payments and Gaming on call. Deploy compatible API/workers first with mode `legacy`; verify anchors, alerts, database migrations, Redis durability, and backups.
5. Set `AVIATOR_WALLET_MODE=main` for production API instances. Confirm new bets are tagged main and monitor all dashboards and reconciliation closely during the rollout.

## Rollback and incidents

- Disable new main bets by setting `AVIATOR_WALLET_MODE=legacy` and restarting API instances. Keep repair/projection workers, Redis stream, and database records available. Existing bets continue settling according to their stored `wallet_mode`; settle every main bet and pending decision through main until terminal.
- On a repair alert, pause rollout. Check worker health/logs, case type, oldest age, attempt count/cap, and Postgres/Redis connectivity. Inspect the exact Redis decision event and ledger rows. Let the idempotent worker retry transient failures; investigate capped or conflicting cases with Payments on call. Never edit balances or clear attempts without a reviewed repair.
- If Redis stream continuity/anchor is lost, fail closed: set new bet mode to legacy, keep existing main bets from falling back to legacy, stop manual stream writes/trimming, preserve Redis snapshots/logs, and page Gaming/Payments. Restore Redis from the configured persistence/backup and verify the anchor and all decision event IDs against durable state before resuming main actions or repairs. If continuity cannot be proven, keep main actions disabled and reconcile each affected bet manually from independent durable evidence.

## Separate future `aviator_wallets` retirement plan

Do not drop or modify `aviator_wallets` in W4. Begin a separate reviewed migration only after all Aviator bets are terminal, no main-wallet repair or decision events remain, reconciliation is clean across the agreed retention window, no running code reads or writes the table, backups and rollback are proven, and product/finance approve the cutover. Then: inventory remaining reads/writes; deploy code that no longer accesses the table while retaining compatibility; verify production telemetry and reconciliation; take and restore-test a final backup; prepare a reversible migration; remove the table only in a separately approved release; monitor and retain the backup through the rollback window.
