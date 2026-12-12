# Aviator W3: Main Balance cashout and repair

## Scope and mode rules

`AVIATOR_WALLET_MODE` still defaults to `legacy` and remains staging-only when set to `main`. A bet's `wallet_mode` is assigned at placement and controls cancel, cashout, crash settlement, and projection after a flag change. Main-mode auto-bet settings return an explicit paused message; the legacy auto-bet path is unchanged. Losing main-mode bets only update bet status/history at crash; they do not post a wallet entry.

Main-mode cashout calls the existing Redis Lua decision. Lua serializes cashout against crash, changes the Redis bet state once, calculates the existing payout formula in minor units, and appends a unique `wallet_mode=main` decision event with bet ID and epoch in the same script. The API then posts `AVIATOR_BET_PAYOUT` to `cash_balance` through `WalletLedgerService.post` and `minor_to_main_amount` in one PostgreSQL transaction. The ledger reference is `AVIATOR_BET` plus the bet ID. A database failure returns `state=credit_pending`; the stream repair worker credits the exact payout from the event. Replays use Redis's stored decision and the unique ledger idempotency constraint.

## Repair queries

No W2 report file was present in the workspace. These are the W3 PostgreSQL candidate queries to run alongside stream inspection. They report candidates; the worker independently verifies Redis state before making a registration refund.

```sql
-- (a) Main debits with pending/unknown Redis registration older than grace.
SELECT b.id AS bet_id, b.user_id, b.panel, b.round_id, b.created_at,
       b.redis_registration_state
FROM aviator_bets AS b
JOIN wallet_ledger AS d
  ON d.reference_type = 'AVIATOR_BET'
 AND d.reference_id = b.id::text
 AND d.entry_type = 'AVIATOR_BET_DEBIT'
WHERE b.wallet_mode = 'main'
  AND b.redis_registration_state IN ('pending', 'unknown')
  AND b.created_at < now() - interval '60 seconds'
  AND NOT EXISTS (
    SELECT 1 FROM wallet_ledger AS r
    WHERE r.reference_type = 'AVIATOR_BET'
      AND r.reference_id = b.id::text
      AND r.entry_type IN ('AVIATOR_BET_REFUND', 'AVIATOR_BET_PAYOUT')
  )
ORDER BY b.created_at;

-- (b/c) Repair backlog and retry state. Verify each decision against its
-- wallet_mode=main Redis stream event before running a repair.
SELECT case_type, bet_id, event_id, attempt_count, first_seen_at,
       next_attempt_at, last_error
FROM aviator_wallet_repairs
WHERE completed_at IS NULL
ORDER BY first_seen_at;

-- (b/c) Main bet ledger movements; any impossible pair is report-only/alert.
SELECT b.id AS bet_id, b.status, b.wallet_mode,
       count(*) FILTER (WHERE l.entry_type = 'AVIATOR_BET_DEBIT') AS debits,
       count(*) FILTER (WHERE l.entry_type = 'AVIATOR_BET_REFUND') AS refunds,
       count(*) FILTER (WHERE l.entry_type = 'AVIATOR_BET_PAYOUT') AS payouts
FROM aviator_bets AS b
LEFT JOIN wallet_ledger AS l
  ON l.reference_type = 'AVIATOR_BET' AND l.reference_id = b.id::text
WHERE b.wallet_mode = 'main'
GROUP BY b.id, b.status, b.wallet_mode
HAVING count(*) FILTER (WHERE l.entry_type = 'AVIATOR_BET_DEBIT') <> 1
    OR count(*) FILTER (WHERE l.entry_type = 'AVIATOR_BET_REFUND') > 1
    OR count(*) FILTER (WHERE l.entry_type = 'AVIATOR_BET_PAYOUT') > 1
    OR (count(*) FILTER (WHERE l.entry_type = 'AVIATOR_BET_REFUND') > 0
        AND count(*) FILTER (WHERE l.entry_type = 'AVIATOR_BET_PAYOUT') > 0);

-- Main cash ledger reconciliation uses all cash movements, not only Aviator.
WITH ledger AS (
  SELECT wallet_id, field,
         (array_agg(balance_before ORDER BY id))[1]
           + sum(amount) AS expected_balance,
         (array_agg(balance_after ORDER BY id DESC))[1] AS last_balance
  FROM wallet_ledger
  WHERE field = 'cash_balance'
  GROUP BY wallet_id, field
)
SELECT w.id AS wallet_id, w.user_id, w.cash_balance,
       l.expected_balance, l.last_balance
FROM wallets AS w
LEFT JOIN ledger AS l ON l.wallet_id = w.id AND l.field = 'cash_balance'
WHERE l.wallet_id IS NULL
   OR w.cash_balance <> l.expected_balance
   OR w.cash_balance <> l.last_balance;
```

The Redis stream is authoritative for decision cases (cancel accepted/refund missing and cashout decided/credit missing), so those are found by scanning unacknowledged `wallet_mode=main` entries and comparing their bet IDs and event IDs to `wallet_ledger`. The database cannot safely infer the missing decision from a bet status alone. Unknown event shapes, conflicting ledger movements, and other mismatches are report-only and alert; they are never auto-fixed.

## Repair and retention

The new Render worker uses a Redis consumer group, `XAUTOCLAIM`, PostgreSQL `FOR UPDATE SKIP LOCKED` candidate reads, per-bet repair rows with a unique `(case_type, bet_id)`, exponential backoff, and a 12-attempt cap. The registration refund is fenced in Redis: the worker checks the bet hash, registration marker, and bet event in the stream first, then a Lua claim checks those sources again atomically before marking the ID refunded. If any registration exists, it marks/reconstructs registration; it refunds only when Redis proves there is no bet. PostgreSQL bet and wallet row locks plus ledger idempotency protect concurrent worker copies.

The decision stream is deliberately never trimmed by application code. Its existing capacity guard fails closed when the stream reaches its configured limit; main actions additionally verify the anchored event's presence. Main cancel/cashout events are put in a pending-event set atomically with the decision and removed only after the ledger transaction commits. The consumer group acknowledges only after repair/confirmation. The pending set is a confirmation index, not permission to trim individual entries; no trim policy is enabled. If the stream or anchor is missing or inconsistent, the worker alerts and stops repairs, and Lua rejects main-mode actions. It does not guess a balance or recreate a lost stream.

Redis persistence and recovery guarantees are those of the configured Redis service only. Before enablement, verify on the Render Redis host/service: persistence mode and fsync policy, backup/snapshot cadence and restore procedure, `maxmemory-policy` is not an eviction policy that can evict Aviator keys, memory headroom for the stream, and that no external `MAXLEN`/`XTRIM` automation targets this stream. A Redis restart/loss may lose writes according to that service's configured durability; this design does not claim stronger durability.

## Metrics, alerts, and run instructions

The repair worker publishes candidate count and oldest age by case, cumulative repair attempts and failures, registration-debit backlog, cashout-credit backlog, missing-refund backlog, ledger mismatch count, stream health, and attempt-cap count. The alert rules are in `docs/aviator-wallet-alerts.yml`; severity and owning team are labels on each rule. Unexpected conflicts raise a Sentry alert and remain untouched.

Run integration tests with a migrated disposable PostgreSQL database in `TEST_DATABASE_URL` and a dedicated disposable Redis database 15 in `AVIATOR_TEST_REDIS_URL`:

```powershell
$env:TEST_DATABASE_URL = 'postgresql+psycopg://.../sat_test'
$env:AVIATOR_TEST_REDIS_URL = 'redis://.../15'
.venv\Scripts\python -m pytest tests/aviator/test_main_wallet_transactions.py tests/aviator/test_main_wallet_routing.py tests/aviator/test_redis_integration.py
```

The tests refuse Redis URLs outside database 15. PostgreSQL transaction tests skip when `TEST_DATABASE_URL` is absent or points to a non-PostgreSQL engine; real Redis Lua integration tests skip when `AVIATOR_TEST_REDIS_URL` is absent. Do not describe SQLite-only runs as validating row locks, Lua races, or worker concurrency.

## Flag and rollback

Keep `AVIATOR_WALLET_MODE=legacy` by default. For staging, apply the W2 and W3 migrations, verify the Render repair worker and projection worker, bootstrap and verify the stream anchor once if needed, confirm Redis host settings and alerts, then set `AVIATOR_WALLET_MODE=main` only in staging. To roll back new bet creation, set it to `legacy` and restart API instances. Existing bets continue to settle by their stored `wallet_mode`; keep both workers and the Redis stream available until all main-mode bets and pending decisions are drained. Never delete the repair rows, stream, or migrations as part of rollback.
