"""Read-only Redis-to-PostgreSQL Aviator projection reconciliation report."""
from __future__ import annotations

import asyncio
import json
from collections import Counter
from datetime import datetime, timezone

from redis.asyncio import Redis
from sqlalchemy import func, select

from app.config import settings
from app.database import SessionLocal
from app.models.aviator_redis import (AviatorProjectionEvent, AviatorRedisWallet,
    AviatorRedisWalletLedger)
from app.services.aviator_persistence import STREAM_KEY
from app.services.aviator_redis import PREFIX, PROJECTION_METRICS_KEY


async def build_report(redis: Redis) -> dict:
    """Compare stream entries, projection dispositions, ledger, and virtual balances."""
    event_counts: Counter[str] = Counter()
    stream_ids: set[str] = set()
    page_start = "-"
    while True:
        page = await redis.xrange(STREAM_KEY, min=page_start, max="+", count=1000)
        if not page:
            break
        for stream_id, fields in page:
            stream_id = stream_id.decode() if isinstance(stream_id, bytes) else str(stream_id)
            raw = fields.get("event", fields.get(b"event", "{}"))
            if isinstance(raw, bytes):
                raw = raw.decode()
            try:
                event = json.loads(raw)
            except (TypeError, ValueError):
                event = {}
            event_id = str(event.get("event_id") or stream_id)
            event_counts[event_id] += 1
            stream_ids.add(stream_id)
        last_id = page[-1][0]
        last_id = last_id.decode() if isinstance(last_id, bytes) else str(last_id)
        page_start = f"({last_id}"
        if len(page) < 1000:
            break

    with SessionLocal() as db:
        projections = db.execute(select(AviatorProjectionEvent.event_id,
            AviatorProjectionEvent.stream_id, AviatorProjectionEvent.status)).all()
        projection_by_event = {event_id: (stream_id, status)
            for event_id, stream_id, status in projections}
        wallets = dict(db.execute(select(AviatorRedisWallet.user_id,
            AviatorRedisWallet.balance_minor)).all())
        duplicate_ledger = db.execute(select(AviatorRedisWalletLedger.user_id,
            AviatorRedisWalletLedger.idempotency_key,
            func.count(AviatorRedisWalletLedger.id).label("n"))
            .group_by(AviatorRedisWalletLedger.user_id, AviatorRedisWalletLedger.idempotency_key)
            .having(func.count(AviatorRedisWalletLedger.id) > 1)).all()

    missing = [event_id for event_id in event_counts
        if event_id not in projection_by_event or projection_by_event[event_id][1] == "stale_epoch"]
    stale = [event_id for event_id, (_, status) in projection_by_event.items() if status == "stale_epoch"]
    orphaned = [event_id for event_id, (stream_id, _) in projection_by_event.items()
        if stream_id not in stream_ids]

    redis_wallets: dict[int, int] = {}
    async for key in redis.scan_iter(match=f"{PREFIX}wallet:*"):
        text_key = key.decode() if isinstance(key, bytes) else str(key)
        user_id = int(text_key.rsplit(":", 1)[-1])
        value = await redis.get(key)
        redis_wallets[user_id] = int(value or 0)
    balance_mismatches = []
    for user_id in sorted(set(wallets) | set(redis_wallets)):
        pg_balance = wallets.get(user_id)
        redis_balance = redis_wallets.get(user_id)
        if pg_balance != redis_balance:
            balance_mismatches.append({"user_id": user_id, "redis_minor": redis_balance,
                "postgres_minor": pg_balance})
    metrics = await redis.hgetall(PROJECTION_METRICS_KEY)
    metrics = {(key.decode() if isinstance(key, bytes) else str(key)):
        int(value.decode() if isinstance(value, bytes) else value) for key, value in metrics.items()}
    return {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "stream_event_count": sum(event_counts.values()),
        "unique_event_id_count": len(event_counts),
        "duplicate_event_ids": [{"event_id": key, "count": count}
            for key, count in event_counts.items() if count > 1],
        "missing_projection_count": len(missing),
        "missing_projection_event_ids": missing[:100],
        "stale_epoch_count": len(stale),
        "stale_epoch_event_ids": stale[:100],
        "orphan_projection_count": len(orphaned),
        "duplicate_ledger_rows": [{"user_id": int(uid), "event_id": str(key), "count": int(n)}
            for uid, key, n in duplicate_ledger],
        "balance_mismatch_count": len(balance_mismatches),
        "balance_mismatches": balance_mismatches[:100],
        "projection_metrics": metrics,
    }


async def main() -> None:
    if not settings.REDIS_URL:
        raise RuntimeError("REDIS_URL is required for Aviator reconciliation")
    redis = Redis.from_url(settings.REDIS_URL.get_secret_value(), decode_responses=True)
    try:
        print(json.dumps(await build_report(redis), indent=2, sort_keys=True))
    finally:
        await redis.aclose()


if __name__ == "__main__":
    asyncio.run(main())
