# Phase 2A transactional outbox

## Delivery behavior

Lottery settlement inserts its `LOTTERY_RESULT` event into `outbox_events` using the settlement's existing SQLAlchemy session before the domain transaction commits. When `OUTBOX_ENABLED=false` (the default), the existing direct WebSocket publish path is unchanged. When enabled, the same `LOTTERY_RESULT` broadcast is omitted from the direct path and is published by the outbox relay; per-bet settlement and wallet-balance events remain on their current paths.

The relay takes one due row at a time using `SELECT ... FOR UPDATE SKIP LOCKED`, publishes an envelope compatible with `WebSocketManager` (`origin`, `userId`, `message`) to `sat:websocket:events`, then marks the row sent. A failure increases `attempts`, records only the exception class in `last_error`, and applies exponential retry delay capped at 60 seconds. At the eighth failed attempt the row becomes `failed`; later due rows remain eligible. The worker exports `outbox_backlog_size`, `outbox_oldest_pending_age_seconds`, and `outbox_failed_count` through the existing worker metrics interface.

Delivery is **at-least-once**. If Redis accepts a publish and the relay crashes before the database marks the row sent, a later run will publish it again. Pub/Sub does not retain messages for disconnected subscribers. WebSocket consumers must tolerate duplicate `LOTTERY_RESULT` messages using the stable `(gameType, issueNumber)` identity. Monitor the failed count and inspect/replay poison rows through an operator procedure; do not delete them as routine cleanup.

## Enable and disable

1. Apply the additive Alembic migration through the API release step and confirm `outbox_events` exists.
2. Deploy the relay worker and confirm it reports zero backlog (it safely idles with no rows).
3. In Render, set `OUTBOX_ENABLED=true` on both `sat-api` and `sat-lottery-worker` environment groups, then deploy both. The settlement may be initiated by either the API current-period path or lottery worker, so both producer processes must use the same flag.
4. Confirm a staging lottery period settlement creates one outbox row, relay publishes it, and clients receive the expected `LOTTERY_RESULT`. Watch for duplicate event identity and monitor backlog/failed metrics.

To disable, set `OUTBOX_ENABLED=false` on both producer services and deploy them. New settlements return to the existing direct publish path. The relay can be stopped after all pending rows are either sent or deliberately retained for later review. Do not drop the outbox table as part of flag rollback.

## Rollback

The application rollback is to disable the flag on both producers and redeploy the prior producer release. Keep the migration and table in place; it is additive and harmless while unused. If a failed release needs schema rollback, first disable producers, stop the relay, verify no pending/failed events need retention, back up/export the outbox, then run the Phase 2A downgrade. Downgrade deletes outbox rows and should not be used as the normal application rollback. A Redis publish followed by crash before the sent commit may produce a duplicate; consumers must remain idempotent.
