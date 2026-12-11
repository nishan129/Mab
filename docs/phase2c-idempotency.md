# Phase 2C: PostgreSQL command idempotency

## Existing protections inspected

| Command | Existing protection | Coverage gap |
|---|---|---|
| Lottery bet | `lottery_bets` unique `(user_id, idempotency_key)` and request hash replay check | Key was required at the route; no durable response snapshot/expiry. |
| Cricket bet | `cricket_bets` unique `(user_id, idempotency_key)` plus request comparison | Key was in the body; no shared response snapshot/expiry. |
| Cashier deposit | `payment_orders.idempotency_key` unique globally; service checks user, amount, channel | Global scope; no response snapshot/expiry. |
| Withdrawal create | `withdrawal_orders.idempotency_key` unique globally; service checks user, amount, payout method | Global scope; no response snapshot/expiry. |
| Withdrawal cancel | No command idempotency key; wallet ledger release has a unique operation key | Ledger uniqueness alone does not preserve/replay the API result. |
| Deposit UTR submit | Unique normalized UTR claim prevents reuse across orders | Does not replay a command response. |
| Wallet ledger | Unique ledger idempotency constraints | Protect individual ledger entries, not API command replay. |

The legacy `idempotency_records` table already existed with a global `key` primary key but was unused. Phase 2C extends it additively and uses a generated internal primary key plus unique `(user_id, command_type, idempotency_key)`. Existing per-command constraints remain in place and continue to protect legacy clients while the flag is off. When the shared feature is enabled, the shared row is authoritative and the command table receives no public key, allowing key expiry and correct cross-user scoping.

## Contract and retention

Keys are optional during rollout. With `IDEMPOTENCY_ENABLED=true`, supported requests with a key store the response snapshot and command mutation in one SQL transaction. Same scope and fingerprint replays the snapshot; a changed fingerprint returns HTTP 409. Requests without a key and all requests with the flag off retain the old code path. Retention is seven days by default (`IDEMPOTENCY_RETENTION_HOURS=168`); expired rows are removed on reuse. An operational cleanup job should later delete expired rows in batches.

The contract currently applies to lottery bet, live cricket bet, deposit creation, UTR submission, withdrawal creation, and withdrawal cancellation. The Aviator Redis/Lua path is unchanged. Demo cricket bets do not mutate wallet or durable betting tables and remain on their existing simulator behavior.

## Transaction and concurrency

The shared service inserts the scoped claim, runs the domain operation without committing, stores a JSON response snapshot, and commits once. A domain error rolls back the claim and mutation. The scoped unique index serializes concurrent inserts; a loser reads the committed winner and returns its response. This assumes PostgreSQL's normal unique-index conflict behavior. SQLite tests cover replay, changed body, rollback, and expiry; PostgreSQL concurrency still needs staging verification.

## Rollout

1. Apply `alembic upgrade head` before enabling the flag.
2. Deploy API and frontend with `IDEMPOTENCY_ENABLED=false`; existing headers/body keys remain accepted.
3. Enable `IDEMPOTENCY_ENABLED=true` on the API after schema and monitoring are confirmed.
4. Frontend generates one UUID for each pending logical command and reuses it after a failed call; successful calls clear the pending key.
5. Disable by setting the flag false and restarting API instances. Existing domain-level constraints remain active.

Do not enable on instances with an unapplied migration. Database rollback is `alembic downgrade 2b_leadership_epochs`; this drops only the new scope columns/indexes and discards Phase 2C snapshots. Take a backup before downgrade if any response snapshots must be retained.
