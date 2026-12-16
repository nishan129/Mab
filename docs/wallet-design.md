# Central wallet design

## Scope and invariants

PostgreSQL `wallets` and `wallet_ledger` are the authoritative money records. A game must not calculate spendable funds from Redis or a client value. Every committed balance movement updates the wallet and appends ledger movement rows in the same database transaction. Money uses `Decimal` and the existing two-decimal quantization rule. Redis and WebSocket delivery are post-commit projections and cannot veto or roll back a committed movement.

This document proposes the target design only. It does not implement it.

## Data model

- Keep `Wallet` as the per-user balance buckets and `WalletLedger` as the append-only movement journal.
- Add `request_hash` to `WalletLedger` so a reused idempotency key can be checked against the canonical operation payload. Do not store a serialized replay-result column: the original result is derived from the immutable ledger movement and operation reference.
- Add a `WalletHold` table for reservations: wallet/user, amount, source bucket, status (`ACTIVE`, `SETTLED`, `RELEASED`), unique idempotency key, request hash, reference type/id, and timestamps. Index `(wallet_id, status)` and the reference tuple. Each hold transition is also represented by ledger movement rows.
- Add a transactional outbox table with unique event key, wallet ID, monotonically increasing wallet version, committed balance snapshot, and delivery state. Allocate versions while holding the wallet row lock. Publishers process committed outbox rows asynchronously.
- Retain the existing unique constraints on `(wallet_id, idempotency_key, field)`, `(transaction_id, field)`, and the partial reference/type/field key. Before adding request hash or hold uniqueness, inspect and report duplicates. Use additive reversible migrations only.

## Operations catalogue

Extend `WalletLedgerService` with `debit`, `credit`, `hold`, `release`, `settle`, `refund`, and `adjust`. All accept a caller `Session` so a game/order row and wallet movement can commit atomically; convenience wrappers may own a transaction when no session is supplied. Return a typed result containing movement IDs, before/after values, wallet version, and replay status. Same key and same request hash returns the original result derived from the existing record. Same key with a different hash is rejected. Failed validation writes no idempotency record, so retrying with a fresh key is possible. Lock the wallet, recheck idempotency under the lock, check funds, append the movement, enqueue the balance event, and leave commit ownership with the caller.

`debit` and `credit` move one bucket; `refund` is an idempotent credit linked to the original reference; `adjust` requires an admin actor and reason. A hold reserves a stated amount; release restores availability; settle consumes the hold and records its final debit/payout without allowing a second settlement. Entry types stay domain-specific. Add `FANTASY_PRIZE` for a fantasy prize credit; prefer existing enum values for other operations unless a caller’s semantics truly differ.

## Lock order

Place the canonical rule in the wallet service module docstring:

```text
Lock order: engine/round/game-state row, then bet/order/hold rows, then wallet rows.
When an operation touches multiple bets/orders at one tier, lock them in stable primary-key
order. Lock multiple wallet rows in ascending user_id order. Never acquire an earlier-tier
row after a later-tier row. Aviator follows game-state -> bet -> wallet.
```

Callers violating or not clearly following this order include withdrawal/admin decision paths that acquire order and wallet locks in differing sequences; Cricket settlement/action paths with different bet/wallet sequencing; fantasy entry/prize paths; and Aviator’s mixed legacy/main paths. Exchange multi-wallet paths must consistently sort by user ID. Review exact transaction call chains during each migration because helper-level `FOR UPDATE` can introduce a wallet lock after the caller has already acquired other rows.

On PostgreSQL deadlock or lock timeout (`40P01`, `55P03`, `57014`), roll back the entire operation. Configure bounded `lock_timeout` and `statement_timeout` per transaction. Retry only with the same idempotency key and a bounded backoff; do not retry integrity or insufficient-funds failures.

## Holds

Prefer explicit `WalletHold` rows plus ledger movements over inferring active holds from ledger pairs. Today, withdrawal `WITHDRAW_RESERVE` debits cash/bonus balances and increases `frozen_withdrawal`; `WITHDRAW_RELEASE` credits the original cash/bonus buckets and decreases frozen amount. Exchange `EXCHANGE_ORDER_RESERVE` debits cash/bonus balances; `EXCHANGE_ORDER_RELEASE` credits unused amounts. These are ledger-backed bucket movements, not an independent hold state machine. The hold table will identify the outstanding reservation and enforce one terminal transition. Migrate withdrawal and exchange holds while preserving their existing accounting semantics and references.

## Real-time publication and failure matrix

The wallet transaction writes an outbox event and increments wallet version atomically. A publisher updates the Redis balance cache and pushes the versioned balance over the existing user WebSocket/SSE after commit. Consumers ignore stale versions. Cache or push failures are logged and retried; they never reverse money. Reads that authorize wagers always lock/read PostgreSQL.

| Failure | Money result | Recovery |
|---|---|---|
| Validation/insufficient funds | No commit or ledger movement | User may retry with a new key after correcting input |
| Database transaction failure | Wallet, game row, ledger, outbox all roll back | Retry same key after transient failure |
| Duplicate same request | No second movement | Return existing operation result |
| Same key, changed payload | Reject | Caller creates a new key for a genuinely new request |
| Redis unavailable | Committed operation stands | Outbox retry refreshes cache later |
| WebSocket/SSE unavailable | Committed operation stands | Client refetches PostgreSQL-backed balance |

## Reconciliation, security, and observability

Run a read-only reconciliation that compares each wallet bucket with its opening balance plus ledger deltas; report wallets with no opening row separately. Also report duplicate idempotency/reference groups, active holds past threshold, undelivered outbox rows, and game transactions lacking matching ledger movements. Emit counts, durations, oldest pending age, and structured operation outcome/reason metrics. Never log tokens, credentials, or full payment data.

Authorize mutations by authenticated user and role, validate game/order references server-side, and require an actor/reason for admin adjustments. Restrict hold release/settlement to the owning workflow. Do not trust client amounts, balances, or multipliers.

## Rollout and rollback

Use a feature flag per game/caller. Shadow-compare proposed service results without moving money, then enable one caller group at a time. Keep a rollback flag that routes new operations to the prior implementation only while the new path is disabled; never dual-write. Reconcile after each enablement and retain append-only movements. If a release must roll back, stop new operations through the new path, drain in-flight work, preserve committed ledger/outbox history, and deploy the previous caller version. Do not delete migrations or reverse committed financial movements.

Migration order: Cricket and Aviator first (highest money risk), then Win Go/5D/K3/MotoRace, Exchange, Fantasy, then cashier, bonus, and admin.
