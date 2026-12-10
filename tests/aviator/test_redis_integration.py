"""Real Lua integration checks; opt in with AVIATOR_TEST_REDIS_URL using DB 15."""
import asyncio
import os
from urllib.parse import urlparse

import pytest

from app.services import aviator_redis as ar

pytestmark = pytest.mark.skipif(
    not os.getenv("AVIATOR_TEST_REDIS_URL"),
    reason="Set AVIATOR_TEST_REDIS_URL to an isolated disposable Redis DB 15",
)


def _test_redis_url() -> str:
    url = os.getenv("AVIATOR_TEST_REDIS_URL", "")
    if not url:
        pytest.skip("Set AVIATOR_TEST_REDIS_URL to an isolated disposable Redis DB 15")
    if urlparse(url).path not in {"/15", "/15/"}:
        pytest.fail("Refusing to flush Redis: AVIATOR_TEST_REDIS_URL must select database 15")
    return url


@pytest.mark.asyncio
async def test_lua_wallet_idempotency_cancel_and_cashout_races():
    from redis.asyncio import Redis

    redis = Redis.from_url(_test_redis_url(), decode_responses=True)
    try:
        await redis.flushdb()
        await ar.preload_scripts(redis)
        rid, uid = 77001, 88001
        await redis.hset(ar.ROUND_KEY, mapping={"round_id": rid, "state": "BETTING",
            "start_ts": 0, "ends_ts": 9999999999999, "crash_point": "50"})
        await ar.set_wallet_balance(redis, uid, 5000)

        insufficient = await ar.place_bet(redis, user_id=uid, panel=1, amount_minor=6000,
            request_key="integration-insufficient-funds")
        assert insufficient["ok"] is False

        bet = await ar.place_bet(redis, user_id=uid, panel=1, amount_minor=1000,
            request_key="integration-place-once")
        repeated = await ar.place_bet(redis, user_id=uid, panel=1, amount_minor=1000,
            request_key="integration-place-once")
        assert bet["ok"] is True and repeated == bet
        assert await ar.get_wallet_balance(redis, uid) == 4000

        cancelled = await ar.cancel_bet(redis, user_id=uid, panel=1,
            request_key="integration-cancel-once")
        repeated_cancel = await ar.cancel_bet(redis, user_id=uid, panel=1,
            request_key="integration-cancel-once")
        assert cancelled["ok"] is True and repeated_cancel == cancelled
        assert await ar.get_wallet_balance(redis, uid) == 5000

        # A second panel demonstrates that concurrent cashouts are serialized by Lua.
        other = await ar.place_bet(redis, user_id=uid, panel=2, amount_minor=1000,
            request_key="integration-place-cashout")
        assert other["ok"] is True
        sec, usec = await redis.time()
        now_ms = int(sec) * 1000 + int(usec) // 1000
        promoted = await ar.promote_bets(redis, rid, now_ms, now_ms + 60000, 0.1)
        assert promoted["ok"] is True
        outcomes = await asyncio.gather(
            ar.cashout(redis, user_id=uid, panel=2, round_id=rid,
                request_key="integration-cashout-a", growth_rate=0.1),
            ar.cashout(redis, user_id=uid, panel=2, round_id=rid,
                request_key="integration-cashout-b", growth_rate=0.1),
        )
        assert sum(bool(outcome["ok"]) for outcome in outcomes) == 1
        assert await ar.get_wallet_balance(redis, uid) > 4000

        # Same request key must return the original successful payout.
        success = next(outcome for outcome in outcomes if outcome["ok"])
        success_key = "integration-cashout-a" if outcomes[0]["ok"] else "integration-cashout-b"
        replay = await ar.cashout(redis, user_id=uid, panel=2, round_id=rid,
            request_key=success_key, growth_rate=0.1)
        assert replay == success
    finally:
        await redis.flushdb()
        await redis.aclose()


@pytest.mark.asyncio
async def test_lua_cashout_after_crash_is_rejected_once():
    from redis.asyncio import Redis

    redis = Redis.from_url(_test_redis_url(), decode_responses=True)
    try:
        await redis.flushdb()
        await ar.preload_scripts(redis)
        rid, uid = 77002, 88002
        sec, usec = await redis.time()
        now_ms = int(sec) * 1000 + int(usec) // 1000
        await redis.hset(ar.ROUND_KEY, mapping={"round_id": rid, "state": "BETTING",
            "start_ts": 0, "ends_ts": now_ms + 60000, "crash_point": "2"})
        await ar.set_wallet_balance(redis, uid, 5000)
        bet = await ar.place_bet(redis, user_id=uid, panel=1, amount_minor=1000,
            request_key="integration-crash-bet")
        assert bet["ok"] is True
        await ar.promote_bets(redis, rid, now_ms, now_ms + 100, 0.1)
        crashed = await ar.crash_round(redis, rid, now_ms + 100)
        assert crashed["ok"] is True
        result = await ar.cashout(redis, user_id=uid, panel=1, round_id=rid,
            request_key="integration-cashout-too-late", growth_rate=0.1)
        assert result["ok"] is False
        assert "Too late" in result["error"]
        assert await ar.get_wallet_balance(redis, uid) == 4000
    finally:
        await redis.flushdb()
        await redis.aclose()
