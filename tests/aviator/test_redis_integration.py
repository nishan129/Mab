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
    parsed = urlparse(url)
    if (parsed.hostname or "").lower() not in {"localhost", "127.0.0.1", "::1"}:
        pytest.fail("Refusing Redis integration tests against a non-local host")
    if parsed.path not in {"/15", "/15/"}:
        pytest.fail("Refusing to flush Redis: AVIATOR_TEST_REDIS_URL must select database 15")
    return url


async def _main_stream_anchor(redis) -> str:
    import json
    stream_id = await redis.xadd(f"{ar.PREFIX}stream:events",
        {"event": json.dumps({"event_id": "evt-test-anchor"})})
    anchor = f"{stream_id}|evt-test-anchor"
    await redis.set(ar.WALLET_STREAM_ANCHOR_KEY, anchor)
    return anchor


@pytest.mark.asyncio
async def test_main_mode_bootstrap_and_lua_accept_legacy_stream_record_without_event_id(monkeypatch):
    from redis.asyncio import Redis
    from app.services.aviator_persistence import verify_wallet_stream_anchor
    from app.workers import aviator_wallet_repair

    redis = Redis.from_url(_test_redis_url(), decode_responses=True)
    try:
        await redis.flushdb()
        await ar.preload_scripts(redis)
        await redis.set(ar.PROJECTION_LAG_KEY, 0, ex=10)
        monkeypatch.setattr(aviator_wallet_repair, "_anchor_from_db", lambda: None)
        monkeypatch.setattr(aviator_wallet_repair, "_save_bootstrap_anchor", lambda anchor: anchor)
        stream_id = await redis.xadd(f"{ar.PREFIX}stream:events", {"event": '{"op":"crash"}'})
        anchor = await aviator_wallet_repair.bootstrap_stream_anchor(redis)
        assert anchor == f"{stream_id}|{stream_id}"
        assert await verify_wallet_stream_anchor(redis, anchor)

        await redis.set(ar.LEADER_KEY, "integration-leader:1", ex=30)
        await redis.set(ar.LEADER_EPOCH_KEY, 1)
        await redis.hset(ar.ROUND_KEY, mapping={"round_id": 77002, "state": "BETTING",
            "start_ts": 0, "ends_ts": 9999999999999, "crash_point": "50", "epoch": 1})
        await ar.set_wallet_balance(redis, 88002, 5000)
        result = await ar.place_bet(redis, user_id=88002, panel=1, amount_minor=1000,
            request_key="integration-legacy-stream-anchor")
        assert result["ok"] is True
    finally:
        await redis.aclose()


@pytest.mark.asyncio
async def test_main_mode_reuses_slot_after_terminal_redis_bet_without_virtual_debit():
    import json
    from redis.asyncio import Redis

    redis = Redis.from_url(_test_redis_url(), decode_responses=True)
    try:
        await redis.flushdb()
        await ar.preload_scripts(redis)
        await redis.set(ar.PROJECTION_LAG_KEY, 0, ex=10)
        anchor = await _main_stream_anchor(redis)
        await redis.set(ar.LEADER_KEY, "integration-leader:1", ex=30)
        await redis.set(ar.LEADER_EPOCH_KEY, 1)
        rid, uid, bet_id = 77003, 88004, -77003
        await redis.hset(ar.ROUND_KEY, mapping={"round_id": rid, "state": "BETTING",
            "start_ts": 0, "ends_ts": 9999999999999, "crash_point": "50", "epoch": 1})
        bets_key = ar.bets_key(rid)
        await redis.hset(bets_key, f"{uid}:1", json.dumps({"bet_id": "old-terminal",
            "user_id": uid, "panel": 1, "round_id": rid, "status": "cancelled",
            "amount_minor": 1000, "wallet_mode": "main"}))
        await redis.set(ar.wallet_key(uid), 123456)

        result = await ar.place_bet(redis, user_id=uid, panel=1, amount_minor=500,
            request_key="integration-main-terminal-slot", wallet_mode="main", bet_id=bet_id,
            target_round=rid, expected_epoch=1, balance_minor=12300,
            balance_before_minor=12800, stream_anchor=anchor)

        assert result["ok"] is True
        assert result["bet"]["bet_id"] == str(bet_id)
        assert await redis.get(ar.wallet_key(uid)) == "123456"
    finally:
        await redis.aclose()


@pytest.mark.asyncio
async def test_lua_wallet_idempotency_cancel_and_cashout_races():
    from redis.asyncio import Redis

    redis = Redis.from_url(_test_redis_url(), decode_responses=True)
    try:
        await redis.flushdb()
        await ar.preload_scripts(redis)
        await redis.set(ar.PROJECTION_LAG_KEY, 0, ex=10)
        await redis.xadd(f"{ar.PREFIX}stream:events", {"event": "{}"})
        lease = "integration-leader:1"
        await redis.set(ar.LEADER_KEY, lease, ex=30)
        await redis.set(ar.LEADER_EPOCH_KEY, 1)
        rid, uid = 77001, 88001
        await redis.hset(ar.ROUND_KEY, mapping={"round_id": rid, "state": "BETTING",
            "start_ts": 0, "ends_ts": 9999999999999, "crash_point": "50", "epoch": 1})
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

        cancelled = await ar.cancel_bet(redis, user_id=uid, panel=1, round_id=rid,
            request_key="integration-cancel-once")
        repeated_cancel = await ar.cancel_bet(redis, user_id=uid, panel=1, round_id=rid,
            request_key="integration-cancel-once")
        assert cancelled["ok"] is True and repeated_cancel == cancelled
        other_round = await ar.cancel_bet(redis, user_id=uid, panel=1, round_id=rid + 1,
            request_key="integration-cancel-once")
        assert other_round["reason_code"] == "IDEMPOTENCY_CONFLICT"
        assert await ar.get_wallet_balance(redis, uid) == 5000

        # A second panel demonstrates that concurrent cashouts are serialized by Lua.
        other = await ar.place_bet(redis, user_id=uid, panel=2, amount_minor=1000,
            request_key="integration-place-cashout")
        assert other["ok"] is True
        sec, usec = await redis.time()
        now_ms = int(sec) * 1000 + int(usec) // 1000
        promoted = await ar.promote_bets(redis, rid, now_ms, now_ms + 60000, 0.1,
            lease_token=lease, epoch=1)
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
async def test_legacy_wallet_can_accept_bet_above_unrelated_main_cash_balance():
    """Characterize legacy mode: Redis checks its virtual wallet, not Postgres cash."""
    from redis.asyncio import Redis

    redis = Redis.from_url(_test_redis_url(), decode_responses=True)
    try:
        await redis.flushdb()
        await ar.preload_scripts(redis)
        await redis.set(ar.PROJECTION_LAG_KEY, 0, ex=10)
        await redis.xadd(f"{ar.PREFIX}stream:events", {"event": "{}"})
        rid, uid = 77301, 88301
        await redis.hset(ar.ROUND_KEY, mapping={"round_id": rid, "state": "BETTING",
            "start_ts": 0, "ends_ts": 9999999999999, "crash_point": "50", "epoch": 0})
        # Default legacy virtual wallet is 1,000,000 paisa (₹10,000). This bet
        # exceeds a hypothetical ₹823.20 main cash balance, which is not read here.
        await ar.set_wallet_balance(redis, uid, 1_000_000)
        result = await ar.place_bet(redis, user_id=uid, panel=1, amount_minor=100_000,
            request_key="legacy-above-main-cash")
        assert result["ok"] is True
        assert await ar.get_wallet_balance(redis, uid) == 900_000
    finally:
        await redis.flushdb()
        await redis.aclose()


@pytest.mark.asyncio
async def test_lua_idempotency_enabled_replay_fingerprint_and_same_key_race():
    from redis.asyncio import Redis

    redis = Redis.from_url(_test_redis_url(), decode_responses=True)
    try:
        await redis.flushdb()
        await ar.preload_scripts(redis)
        await redis.set(ar.PROJECTION_LAG_KEY, 0, ex=10)
        await redis.xadd(f"{ar.PREFIX}stream:events", {"event": "{}"})
        rid, uid = 77101, 88101
        await redis.hset(ar.ROUND_KEY, mapping={"round_id": rid, "state": "BETTING",
            "start_ts": 0, "ends_ts": 9999999999999, "crash_point": "50", "epoch": 9})
        await redis.set(ar.LEADER_EPOCH_KEY, 9)
        await redis.set(ar.LEADER_KEY, "leader:9")
        await ar.set_wallet_balance(redis, uid, 5000)

        same_key = "stable-bet-key-0001"
        first, replay = await asyncio.gather(
            ar.place_bet(redis, user_id=uid, panel=1, amount_minor=1000,
                request_key=same_key, idempotency_enabled=True),
            ar.place_bet(redis, user_id=uid, panel=1, amount_minor=1000,
                request_key=same_key, idempotency_enabled=True),
        )
        assert first["ok"] and replay["ok"]
        assert first == replay
        assert await ar.get_wallet_balance(redis, uid) == 4000
        mismatch = await ar.place_bet(redis, user_id=uid, panel=1, amount_minor=1100,
            request_key=same_key, idempotency_enabled=True)
        assert mismatch["ok"] is False
        assert "different request" in mismatch["error"]

        cancel_key = "stable-cancel-key-001"
        stale = await ar.cancel_bet(redis, user_id=uid, panel=1, round_id=rid - 1,
            request_key=cancel_key, idempotency_enabled=True)
        assert not stale["ok"] and stale["reason_code"] == "ROUND_MISMATCH"
        assert await ar.get_wallet_balance(redis, uid) == 4000
        cancel = await ar.cancel_bet(redis, user_id=uid, panel=1, round_id=rid,
            request_key=cancel_key, idempotency_enabled=True)
        cancel_replay = await ar.cancel_bet(redis, user_id=uid, panel=1, round_id=rid,
            request_key=cancel_key, idempotency_enabled=True)
        assert cancel["ok"] and cancel_replay == cancel
        other_round = await ar.cancel_bet(redis, user_id=uid, panel=1, round_id=rid + 1,
            request_key=cancel_key, idempotency_enabled=True)
        assert other_round["reason_code"] == "IDEMPOTENCY_CONFLICT"
        assert await ar.get_wallet_balance(redis, uid) == 5000

        # Concurrent identical cashouts serialize through Lua; the second returns the saved result.
        await redis.hset(ar.ROUND_KEY, mapping={"round_id": rid, "state": "BETTING",
            "start_ts": 0, "ends_ts": 9999999999999, "crash_point": "50", "epoch": 9})
        await ar.set_wallet_balance(redis, uid, 5000)
        bet = await ar.place_bet(redis, user_id=uid, panel=2, amount_minor=1000,
            request_key="stable-cashout-bet-01", idempotency_enabled=True)
        assert bet["ok"]
        sec, usec = await redis.time()
        now_ms = int(sec) * 1000 + int(usec) // 1000
        assert (await ar.promote_bets(redis, rid, now_ms, now_ms + 60000, 0.1,
            lease_token="leader:9", epoch=9))["ok"]
        cash_key = "stable-cashout-key-01"
        results = await asyncio.gather(*[
            ar.cashout(redis, user_id=uid, panel=2, round_id=rid,
                request_key=cash_key, growth_rate=0.1, idempotency_enabled=True)
            for _ in range(2)
        ])
        assert results[0]["ok"] and results[0] == results[1]
        assert await ar.get_wallet_balance(redis, uid) == results[0]["bal"]

        event_ids, events = set(), []
        for _, fields in await redis.xrange(f"{ar.PREFIX}stream:events"):
            event = __import__("json").loads(fields["event"])
            # The fixture inserts one empty stream event to prime the projection lag.
            if not event:
                continue
            events.append(event)
            event_ids.add(event["event_id"])
            assert event["rid"] == rid and event["epoch"] == 9
        assert len(event_ids) == len(events)
        action_events = [event for event in events if event.get("op") in {"bet", "cancel", "cashout"}]
        assert action_events
        assert all(event.get("idempotency_key") for event in action_events)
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
        await redis.set(ar.PROJECTION_LAG_KEY, 0, ex=10)
        await redis.xadd(f"{ar.PREFIX}stream:events", {"event": "{}"})
        lease = "integration-leader:1"
        await redis.set(ar.LEADER_KEY, lease, ex=30)
        await redis.set(ar.LEADER_EPOCH_KEY, 1)
        rid, uid = 77002, 88002
        sec, usec = await redis.time()
        now_ms = int(sec) * 1000 + int(usec) // 1000
        await redis.hset(ar.ROUND_KEY, mapping={"round_id": rid, "state": "BETTING",
            "start_ts": 0, "ends_ts": now_ms + 60000, "crash_point": "2", "epoch": 1})
        await ar.set_wallet_balance(redis, uid, 5000)
        bet = await ar.place_bet(redis, user_id=uid, panel=1, amount_minor=1000,
            request_key="integration-crash-bet")
        assert bet["ok"] is True
        await ar.promote_bets(redis, rid, now_ms, now_ms + 100, 0.1,
            lease_token=lease, epoch=1)
        crashed = await ar.crash_round(redis, rid, now_ms + 100,
            lease_token=lease, epoch=1)
        assert crashed["ok"] is True
        result = await ar.cashout(redis, user_id=uid, panel=1, round_id=rid,
            request_key="integration-cashout-too-late", growth_rate=0.1)
        assert result["ok"] is False
        assert "Too late" in result["error"]
        assert await ar.get_wallet_balance(redis, uid) == 4000
    finally:
        await redis.flushdb()
        await redis.aclose()


@pytest.mark.asyncio
async def test_epoch_handover_rejects_stale_round_writes_and_resumes_round():
    from redis.asyncio import Redis

    redis = Redis.from_url(_test_redis_url(), decode_responses=True)
    try:
        await redis.flushdb()
        await ar.preload_scripts(redis)
        await redis.set(ar.PROJECTION_LAG_KEY, 0, ex=10)
        await redis.xadd(f"{ar.PREFIX}stream:events", {"event": "{}"})
        first_epoch = await ar.acquire_leader(redis, "api-mode", 1)
        assert first_epoch == 1
        assert await ar.acquire_leader(redis, "worker-mode", 1) is None
        first_lease = f"api-mode:{first_epoch}"
        opened = await ar.open_round(redis, {
            "round_id": 99001, "state": "BETTING", "start_ts": 0,
            "ends_ts": 9999999999999, "crash_point": "2.00",
            "server_seed": "seed", "server_seed_hash": "hash",
            "client_seed": "client", "nonce": 99001, "epoch": first_epoch,
        }, stream_event='{"op":"round_open","rid":99001}',
            event={"t": "betting", "rid": 99001}, expected_round_id=0,
            expected_state="", lease_token=first_lease, epoch=first_epoch)
        assert opened["ok"]

        # Lease expiry hands authority to the standby while the round is betting.
        await asyncio.sleep(1.1)
        assert await redis.get(ar.LEADER_KEY) is None
        second_epoch = await ar.acquire_leader(redis, "worker-mode", 1)
        assert second_epoch == first_epoch + 1
        second_lease = f"worker-mode:{second_epoch}"
        stale = await ar.promote_bets(redis, 99001, 1000, 3000, 0.1,
            lease_token=first_lease, epoch=first_epoch)
        assert stale == {"ok": False, "error": "stale_epoch"}
        promoted = await ar.promote_bets(redis, 99001, 1000, 3000, 0.1,
            lease_token=second_lease, epoch=second_epoch)
        assert promoted["ok"]

        # A restart takes a strictly higher epoch and resumes the same RUNNING round.
        await asyncio.sleep(1.1)
        assert await redis.get(ar.LEADER_KEY) is None
        third_epoch = await ar.acquire_leader(redis, "worker-restart", 1)
        assert third_epoch == second_epoch + 1
        third_lease = f"worker-restart:{third_epoch}"
        stale_crash = await ar.crash_round(redis, 99001, 3000,
            lease_token=second_lease, epoch=second_epoch)
        assert stale_crash == {"ok": False, "error": "stale_epoch"}
        crashed = await ar.crash_round(redis, 99001, 3000,
            lease_token=third_lease, epoch=third_epoch)
        assert crashed["ok"]
        duplicate_crash = await ar.crash_round(redis, 99001, 3000,
            lease_token=third_lease, epoch=third_epoch)
        assert duplicate_crash["ok"] is False
        assert (await redis.hget(ar.ROUND_KEY, "state")) == "CRASHED"
        assert (await redis.hget(ar.ROUND_KEY, "epoch")) == str(third_epoch)
    finally:
        await redis.flushdb()
        await redis.aclose()


@pytest.mark.asyncio
async def test_actions_fail_closed_when_event_stream_is_missing():
    from redis.asyncio import Redis

    redis = Redis.from_url(_test_redis_url(), decode_responses=True)
    try:
        await redis.flushdb()
        await ar.preload_scripts(redis)
        await redis.set(ar.PROJECTION_LAG_KEY, 0, ex=10)
        await redis.hset(ar.ROUND_KEY, mapping={"round_id": 77003,
            "state": "BETTING", "epoch": 3})
        await ar.set_wallet_balance(redis, 88003, 5000)
        result = await ar.place_bet(redis, user_id=88003, panel=1, amount_minor=1000,
            request_key="missing-stream-bet-01")
        assert result["ok"] is False
        assert "event history is unavailable" in result["error"]
        assert await ar.get_wallet_balance(redis, 88003) == 5000
    finally:
        await redis.flushdb()
        await redis.aclose()


@pytest.mark.asyncio
async def test_main_wallet_bet_and_cancel_do_not_move_virtual_balance_and_fence_epochs():
    from redis.asyncio import Redis

    redis = Redis.from_url(_test_redis_url(), decode_responses=True)
    try:
        await redis.flushdb()
        await ar.preload_scripts(redis)
        await redis.set(ar.PROJECTION_LAG_KEY, 0, ex=10)
        anchor = await _main_stream_anchor(redis)
        await redis.set(ar.LEADER_EPOCH_KEY, 7)
        await redis.set(ar.LEADER_KEY, "main-wallet-test:7", ex=30)
        await redis.hset(ar.ROUND_KEY, mapping={"round_id": 77005,
            "state": "BETTING", "epoch": 7})
        await ar.set_wallet_balance(redis, 88005, 5000)

        stale = await ar.place_bet(redis, user_id=88005, panel=1, amount_minor=1000,
            request_key="main-stale-epoch-bet", wallet_mode="main", bet_id=-770051,
            target_round=77005, expected_epoch=6, balance_minor=9000, balance_before_minor=10000,
            stream_anchor=anchor)
        assert stale == {"ok": False, "error": "stale_epoch"}

        accepted = await ar.place_bet(redis, user_id=88005, panel=1, amount_minor=1000,
            request_key="main-wallet-bet-key", wallet_mode="main", bet_id=-770052,
            target_round=77005, expected_epoch=7, balance_minor=9000, balance_before_minor=10000,
            stream_anchor=anchor)
        assert accepted["ok"] is True
        assert accepted["bet"]["bet_id"] == "-770052"
        assert await ar.get_wallet_balance(redis, 88005) == 5000
        replay = await ar.place_bet(redis, user_id=88005, panel=1, amount_minor=1000,
            request_key="main-wallet-bet-key", wallet_mode="main", bet_id=-770052,
            target_round=77005, expected_epoch=7, balance_minor=9000, balance_before_minor=10000,
            stream_anchor=anchor)
        assert replay == accepted

        cancelled = await ar.cancel_bet(redis, user_id=88005, panel=1, round_id=77005,
            request_key="main-wallet-cancel-key", expected_epoch=7, main_mode=True,
            stream_anchor=anchor)
        assert cancelled["ok"] is True
        repeated_cancel = await ar.cancel_bet(redis, user_id=88005, panel=1, round_id=77005,
            request_key="main-wallet-cancel-key", expected_epoch=7, main_mode=True,
            stream_anchor=anchor)
        assert repeated_cancel == cancelled
        assert await ar.get_wallet_balance(redis, 88005) == 5000
        stream_rows = await redis.xrevrange(f"{ar.PREFIX}stream:events", count=1)
        assert '"wallet_mode":"main"' in stream_rows[0][1]["event"]

        pending = await ar.place_bet(redis, user_id=88005, panel=2, amount_minor=1000,
            request_key="main-wallet-bet-panel2", wallet_mode="main", bet_id=-770053,
            target_round=77005, expected_epoch=7, balance_minor=8000, balance_before_minor=9000,
            stream_anchor=anchor)
        assert pending["ok"]

        await redis.set(ar.LEADER_EPOCH_KEY, 8)
        stale_cancel = await ar.cancel_bet(redis, user_id=88005, panel=2, round_id=77005,
            request_key="main-stale-epoch-cancel", expected_epoch=7, main_mode=True,
            stream_anchor=anchor)
        assert stale_cancel == {"ok": False, "error": "stale_epoch"}
        assert await ar.get_wallet_balance(redis, 88005) == 5000
    finally:
        await redis.flushdb()
        await redis.aclose()


@pytest.mark.asyncio
async def test_main_cashout_decision_is_atomic_epoch_fenced_and_idempotent():
    from redis.asyncio import Redis
    import json

    redis = Redis.from_url(_test_redis_url(), decode_responses=True)
    try:
        await redis.flushdb()
        await ar.preload_scripts(redis)
        await redis.set(ar.PROJECTION_LAG_KEY, 0, ex=10)
        anchor = await _main_stream_anchor(redis)
        lease = "integration-main-leader:1"
        await redis.set(ar.LEADER_KEY, lease, ex=30)
        await redis.set(ar.LEADER_EPOCH_KEY, 1)
        rid, uid, bet_id = 77101, 88101, -7710101
        await redis.hset(ar.ROUND_KEY, mapping={"round_id": rid, "state": "BETTING",
            "start_ts": 0, "ends_ts": 9999999999999, "crash_point": "50", "epoch": 1})
        placed = await ar.place_bet(redis, user_id=uid, panel=1, amount_minor=1000,
            request_key="integration-main-place", wallet_mode="main", bet_id=bet_id,
            target_round=rid, expected_epoch=1, balance_minor=9000,
            balance_before_minor=10000, stream_anchor=anchor)
        assert placed["ok"] and placed["bet"]["wallet_mode"] == "main"

        sec, usec = await redis.time()
        now_ms = int(sec) * 1000 + int(usec) // 1000
        promoted = await ar.promote_bets(redis, rid, now_ms - 1000, now_ms + 60000, 0.1,
            lease_token=lease, epoch=1)
        assert promoted["ok"]
        cashout = await ar.cashout(redis, user_id=uid, panel=1, round_id=rid,
            request_key="integration-main-cashout", growth_rate=0.1,
            main_mode=True, expected_epoch=1, stream_anchor=anchor)
        replay = await ar.cashout(redis, user_id=uid, panel=1, round_id=rid,
            request_key="integration-main-cashout", growth_rate=0.1,
            main_mode=True, expected_epoch=1, stream_anchor=anchor)
        duplicate = await ar.cashout(redis, user_id=uid, panel=1, round_id=rid,
            request_key="integration-main-cashout-different", growth_rate=0.1,
            main_mode=True, expected_epoch=1, stream_anchor=anchor)
        assert cashout["ok"] and cashout["wallet_mode"] == "main"
        assert cashout["event_id"] == replay["event_id"]
        assert duplicate["ok"] is False
        rows = await redis.xrange(f"{ar.PREFIX}stream:events", min="-", max="+")
        events = [json.loads(fields["event"]) for _, fields in rows]
        decisions = [event for event in events if event.get("op") == "cashout"]
        assert len(decisions) == 1
        assert decisions[0]["wallet_mode"] == "main"
        assert int(decisions[0]["bet_id"]) == bet_id
        assert decisions[0]["amount_minor"] == cashout["w"]
        assert decisions[0]["epoch"] == 1
        assert decisions[0]["event_id"] == cashout["event_id"]
        assert await redis.sismember(ar.WALLET_PENDING_EVENTS_KEY, cashout["event_id"])
    finally:
        await redis.flushdb()
        await redis.aclose()


@pytest.mark.asyncio
async def test_missing_registration_claim_never_refunds_a_live_redis_bet():
    from redis.asyncio import Redis

    redis = Redis.from_url(_test_redis_url(), decode_responses=True)
    try:
        await redis.flushdb()
        await ar.preload_scripts(redis)
        anchor = await _main_stream_anchor(redis)
        bet_id, user_id, panel, round_id = -991001, 991, 1, 9910
        await redis.hset(ar.bets_key(round_id), f"{user_id}:{panel}",
            '{"bet_id":"-991001","user_id":991,"panel":1,"round_id":9910,"wallet_mode":"main","status":"active"}')
        live = await ar.claim_missing_registration(redis, bet_id=bet_id, user_id=user_id,
            panel=panel, round_id=round_id, stream_anchor=anchor)
        assert live["ok"] is True and live["registered"] is True
        # Redis returns an integer membership result (0/1), not Python bool.
        assert not await redis.sismember(ar.WALLET_REFUNDED_BETS_KEY, str(bet_id))

        missing_id = -991002
        missing = await ar.claim_missing_registration(redis, bet_id=missing_id, user_id=user_id,
            panel=2, round_id=round_id, stream_anchor=anchor)
        repeated = await ar.claim_missing_registration(redis, bet_id=missing_id, user_id=user_id,
            panel=2, round_id=round_id, stream_anchor=anchor)
        assert missing["ok"] and missing["refunded"]
        assert repeated["ok"] and repeated["duplicate"]
        assert await redis.sismember(ar.WALLET_REFUNDED_BETS_KEY, str(missing_id))
    finally:
        await redis.flushdb()
        await redis.aclose()


@pytest.mark.asyncio
async def test_main_cashout_racing_crash_cannot_pay_and_lose_the_same_bet():
    from redis.asyncio import Redis

    redis = Redis.from_url(_test_redis_url(), decode_responses=True)
    try:
        await redis.flushdb()
        await ar.preload_scripts(redis)
        await redis.set(ar.PROJECTION_LAG_KEY, 0, ex=10)
        anchor = await _main_stream_anchor(redis)
        lease, rid, uid, bet_id = "main-race:1", 77201, 88201, -7720101
        await redis.set(ar.LEADER_KEY, lease, ex=30)
        await redis.set(ar.LEADER_EPOCH_KEY, 1)
        await redis.hset(ar.ROUND_KEY, mapping={"round_id": rid, "state": "BETTING",
            "start_ts": 0, "ends_ts": 9999999999999, "crash_point": "50", "epoch": 1,
            "server_seed": "test", "server_seed_hash": "hash", "client_seed": "client", "nonce": 1})
        placed = await ar.place_bet(redis, user_id=uid, panel=1, amount_minor=1000,
            request_key="main-race-place", wallet_mode="main", bet_id=bet_id,
            target_round=rid, expected_epoch=1, balance_minor=9000,
            balance_before_minor=10000, stream_anchor=anchor)
        assert placed["ok"]
        sec, usec = await redis.time()
        now_ms = int(sec) * 1000 + int(usec) // 1000
        assert (await ar.promote_bets(redis, rid, now_ms - 1000, now_ms + 60000, 0.1,
            lease_token=lease, epoch=1))["ok"]

        cashout_result, crash_result = await asyncio.gather(
            ar.cashout(redis, user_id=uid, panel=1, round_id=rid,
                request_key="main-race-cashout", growth_rate=0.1,
                main_mode=True, expected_epoch=1, stream_anchor=anchor),
            ar.crash_round(redis, rid, now_ms + 1000, lease_token=lease, epoch=1))
        final_bet = __import__("json").loads(await redis.hget(ar.bets_key(rid), f"{uid}:1"))
        assert crash_result["ok"]
        if cashout_result["ok"]:
            assert final_bet["status"] == "won" and final_bet["cashed_out"] is True
        else:
            assert final_bet["status"] == "lost" and final_bet["cashed_out"] is False
        assert final_bet["status"] in {"won", "lost"}
    finally:
        await redis.flushdb()
        await redis.aclose()
