# Phase 3B: Aviator action idempotency and projection safety

## Action contract and latency boundary

When `AVIATOR_IDEMPOTENCY_ENABLED=false` or unset, API behavior and Redis action replay semantics remain on the legacy path. When enabled, clients send a stable UUID per action; the Redis Lua script checks the action-scoped `(user, action, key)` record and fingerprint, performs the state/balance mutation, stores the result, publishes the live event, and appends the durable stream event in the same Redis script invocation. No additional client-to-Redis round trip is introduced. Same-key/same-fingerprint calls return the stored result; same-key/different-fingerprint calls fail. Failed business validations are not cached, allowing a valid retry.

The idempotency record TTL is **7 days**, which covers the longest Aviator round plus the retry window. The frontend keeps the UUID after a failed request so a retry of the same action uses the same key. A successful action clears that pending key.

The `<35 ms` target is p95 of the server-side Redis action boundary: immediately before the Lua action call through receipt and decoding of its Redis response. It excludes authentication, request parsing, browser/network/TLS time, SQL projection, and subscriber delivery. Full WSS/API acknowledgement RTT must be reported separately. The Phase 1B document describes the agreed concurrency and sample volume. Staging measurements are required before rollout; no production load testing is allowed.

## Event retention and fail-closed behavior

Every stream event includes a unique event ID, round ID, fencing epoch, and idempotency key when the user supplied one. Aviator action Lua checks the projection heartbeat before mutation and rejects actions when lag is over **60 seconds**, the heartbeat is missing/stale, the stream key has the wrong type, or the stream has reached **500,000 entries**. The stream is not trimmed by this phase. Configure the Redis service with durable persistence and a no-eviction policy appropriate to the Render plan; action-level checks cannot guarantee against host loss, OOM, or an operator deleting the stream. Those conditions require monitoring and recovery from backups/reconciliation.

The projection consumer refreshes lag, pending count, unread count, stream length, and oldest pending age every second, including while idle. A Redis stream entry is acknowledged only after the database transaction commits its event marker and projection. A consumer crash after commit and before `XACK` causes redelivery; the unique event ID prevents applying the event twice. `XAUTOCLAIM` reclaims entries idle for **5 seconds**. Stale epoch events are durably marked `stale_epoch`, logged, and sent to Sentry; they are not applied to wallet/round projections and require investigation.

If Redis accepts an action but PostgreSQL projection is delayed, the response remains successful from Redis's authoritative virtual wallet. The stream retains the event for asynchronous projection. If lag crosses 60 seconds or capacity reaches 500,000, subsequent actions fail closed until the consumer catches up or an operator resolves the storage condition. The reconciliation report is read-only and never adjusts balances.

## Projection and reconciliation operations

Apply the `3b_aviator_projection_safety` Alembic migration before deploying this phase. The worker persists the Redis-leader epoch to `aviator_engine_epoch` before making the lease authoritative; takeover stamps the resumed round with that epoch. The projection validates each event against the durable epoch in the same database transaction as the event marker and domain projection.

Run the report with `python -m app.services.aviator_reconciliation`. It compares stream event IDs with PostgreSQL projection dispositions, detects duplicate event IDs and ledger rows, identifies missing/stale/orphaned projections, and compares Redis virtual balances with projected PostgreSQL virtual balances. It is read-only; do not repair discrepancies by editing rows or balances. Preserve the JSON output with the incident record.

## Enablement and rollback

1. Back up staging Redis and PostgreSQL; apply the additive migration.
2. Deploy the code with `AVIATOR_IDEMPOTENCY_ENABLED=false`; verify projection metrics and consumer health.
3. Confirm the consumer group is current and the stream is below capacity, then enable the flag for API instances and verify stable keys from clients.
4. Roll back by setting the flag to `false` and redeploying/restarting API instances. Keep the additive migration and projection worker running so accepted events continue to drain. Do not drop the tables or delete the stream during rollback.

The flag controls request fingerprint enforcement, not projection safety or event retention checks. Staging is the only acceptable place to benchmark the enabled and disabled modes before production rollout.
