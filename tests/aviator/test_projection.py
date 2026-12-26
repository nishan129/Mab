from datetime import datetime
import asyncio

import pytest
from sqlalchemy import BigInteger, Column, Integer, MetaData, Table, create_engine, insert, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models.aviator_redis import (AviatorEngineEpoch, AviatorProjectionEvent,
    AviatorRedisBet, AviatorRedisRound, AviatorRedisWallet, AviatorRedisWalletLedger)
from app.services import aviator_persistence as projection


@pytest.fixture
def projection_db(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    users = Table("users", MetaData(), Column("id", BigInteger, primary_key=True))
    users.create(engine)
    AviatorRedisWalletLedger.__table__.c.id.type = Integer()
    for model in (AviatorEngineEpoch, AviatorProjectionEvent, AviatorRedisWallet,
                  AviatorRedisRound, AviatorRedisBet, AviatorRedisWalletLedger):
        model.__table__.create(engine)
    AviatorRedisWalletLedger.__table__.c.id.type = BigInteger()
    Session = sessionmaker(bind=engine)
    with Session.begin() as db:
        db.execute(insert(users).values(id=901))
        db.add(AviatorEngineEpoch(id=1, epoch=5, updated_at=datetime.utcnow()))
        db.add(AviatorRedisWallet(user_id=901, balance_minor=1000,
            created_at=datetime.utcnow(), updated_at=datetime.utcnow()))
    monkeypatch.setattr(projection, "SessionLocal", Session)
    yield Session
    engine.dispose()


def _bet_event(event_id="evt-1", epoch=5):
    import json
    return json.dumps({"op": "bet", "event_id": event_id, "epoch": epoch,
        "uid": 901, "rid": 123, "p": 1, "bet_id": "4001", "status": "pending",
        "amount_minor": 100, "auto_cashout_minor": None, "delta_minor": -100,
        "balance_before_minor": 1000, "balance_after_minor": 900,
        "idempotency_key": "one-action", "created_at_ms": 1_800_000_000_000})


def test_projection_replay_applies_ledger_and_balance_once(projection_db):
    raw = _bet_event()
    result = projection._persist_batch([("1000-0", raw), ("1000-0", raw)], 5)
    with projection_db() as db:
        assert db.execute(select(AviatorRedisWallet.balance_minor)
            .where(AviatorRedisWallet.user_id == 901)).scalar_one() == 900
        assert db.query(AviatorRedisWalletLedger).count() == 1
        assert db.query(AviatorProjectionEvent).one().status == "projected"
    assert result["projected"] == 1
    assert result["duplicate"] == 1


@pytest.mark.asyncio
async def test_real_projector_startup_metrics_queries_postgres_round_event_age(caplog):
    """Exercise consume_stream startup and the real Postgres aggregate query."""
    import os
    from urllib.parse import urlsplit
    import redis.asyncio as redis_async

    from app.services.aviator_redis import (PROJECTION_HEALTH_KEY,
        PROJECTION_METRICS_KEY)
    from conftest import TestSessionLocal

    redis_url = os.getenv("AVIATOR_TEST_REDIS_URL") or os.getenv("REDIS_URL")
    if not redis_url:
        pytest.skip("Set local Redis DB 15 in AVIATOR_TEST_REDIS_URL or REDIS_URL")
    parsed = urlsplit(redis_url)
    if parsed.hostname not in {"localhost", "127.0.0.1", "::1"} or parsed.path != "/15":
        pytest.fail("Real projector test refuses Redis except local DB 15")
    redis = redis_async.Redis.from_url(redis_url, decode_responses=True)
    task = None
    try:
        await redis.flushdb()
        with TestSessionLocal() as db:
            epoch = db.get(AviatorEngineEpoch, 1).epoch
        task = asyncio.create_task(projection.consume_stream(redis, "real-projector-regression", epoch))
        deadline = asyncio.get_running_loop().time() + 5
        health = None
        while asyncio.get_running_loop().time() < deadline:
            health = await redis.get(PROJECTION_HEALTH_KEY)
            if health:
                break
            if task.done():
                task.result()
            await asyncio.sleep(.02)
        if health != "up":
            projector_error = task.exception() if task and task.done() else None
            pytest.fail("real projector startup failed; projector exception="
                f"{projector_error!r}; captured logs:\n{caplog.text}")
        metrics = await redis.hgetall(PROJECTION_METRICS_KEY)
        assert metrics["projection_status"] == "up"
        assert "projection_round_event_age_seconds" in metrics
    finally:
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        await redis.aclose()


def test_engine_startup_fails_clearly_when_epoch_singleton_is_missing(monkeypatch):
    from conftest import TestSessionLocal, test_engine
    if test_engine.dialect.name != "postgresql":
        pytest.skip("Engine singleton startup check requires PostgreSQL")
    monkeypatch.setattr(projection, "SessionLocal", TestSessionLocal)
    with TestSessionLocal.begin() as db:
        db.query(AviatorEngineEpoch).filter_by(id=1).delete()
    try:
        with pytest.raises(RuntimeError, match="aviator_engine_epoch singleton row is missing"):
            projection.persist_engine_epoch(1)
    finally:
        with TestSessionLocal.begin() as db:
            if db.get(AviatorEngineEpoch, 1) is None:
                db.add(AviatorEngineEpoch(id=1, epoch=0, wallet_stream_anchor=None,
                    updated_at=datetime.utcnow()))


def test_main_wallet_projection_records_history_without_touching_virtual_balance(projection_db):
    import json
    event = json.loads(_bet_event("evt-main"))
    event.update(event_id="evt-main", bet_id="-4002", wallet_mode="main")
    projection._persist_batch([("1002-0", json.dumps(event))], 5)
    with projection_db() as db:
        assert db.execute(select(AviatorRedisWallet.balance_minor)
            .where(AviatorRedisWallet.user_id == 901)).scalar_one() == 1000
        assert db.query(AviatorRedisWalletLedger).count() == 0
        assert db.get(AviatorRedisBet, -4002).status == "pending"


def test_projection_rejects_stale_epoch_and_records_disposition(projection_db):
    projection._persist_batch([("1001-0", _bet_event("evt-stale", epoch=4))], 5)
    with projection_db() as db:
        event = db.get(AviatorProjectionEvent, "evt-stale")
        assert event.status == "stale_epoch"
        assert db.query(AviatorRedisWalletLedger).count() == 0
        assert db.get(AviatorRedisWallet, 901).balance_minor == 1000


def test_stale_engine_epoch_cannot_write_round_or_projection_rows(projection_db):
    from app.services.aviator_persistence import StaleAviatorEpochError

    with projection_db.begin() as db:
        db.add(AviatorRedisRound(round_id=124, server_seed="secret",
            server_seed_hash="a" * 64, client_seed="fencing-test", nonce=124,
            crash_point=10.0, state="BETTING", betting_ends_at_ms=1_900_000_000_000))
        db.get(AviatorEngineEpoch, 1).epoch = 6

    with pytest.raises(StaleAviatorEpochError):
        projection.start_round_if_due(124, 5)
    with pytest.raises(StaleAviatorEpochError):
        projection.crash_round_in_postgres(124, 1_900_000_000_000, 5)
    with pytest.raises(StaleAviatorEpochError):
        projection.prepare_round(124, 5, 10_000, "fencing-test")
    with pytest.raises(StaleAviatorEpochError):
        projection._persist_batch([("3000-0", _bet_event("evt-stale-engine", epoch=5))], 5)

    with projection_db() as db:
        assert db.get(AviatorRedisRound, 124).state == "BETTING"
        assert db.get(AviatorProjectionEvent, "evt-stale-engine") is None


def test_postgres_projection_insert_uses_returning_for_psycopg_rowcount(monkeypatch):
    import json
    import uuid

    from conftest import TestSessionLocal, test_engine
    if test_engine.dialect.name != "postgresql":
        pytest.skip("This regression specifically covers PostgreSQL/psycopg rowcount behavior")
    factory = TestSessionLocal
    monkeypatch.setattr(projection, "SessionLocal", factory)
    event_id = "pg-projection-" + uuid.uuid4().hex
    stream_id = "pg-stream-" + uuid.uuid4().hex
    round_id = 2_000_000_000 + (uuid.uuid4().int % 100_000_000)
    with factory.begin() as db:
        epoch = db.get(AviatorEngineEpoch, 1)
        if epoch is None:
            db.add(AviatorEngineEpoch(id=1, epoch=777,
                wallet_stream_anchor=None, updated_at=datetime.utcnow()))
            expected_epoch = 777
        else:
            expected_epoch = int(epoch.epoch)
    payload = json.dumps({"op": "round_open", "event_id": event_id,
        "epoch": expected_epoch, "rid": round_id, "server_seed": "test-seed",
        "server_seed_hash": "a" * 64, "client_seed": "projection-test",
        "nonce": round_id, "crash_point": "100.00",
        "betting_ends_at_ms": 1_900_000_000_000})
    first = projection._persist_batch([(stream_id, payload)], expected_epoch)
    replay = projection._persist_batch([(stream_id, payload)], expected_epoch)
    try:
        with factory() as db:
            row = db.get(AviatorRedisRound, round_id)
            assert row is not None and row.state == "BETTING"
            assert db.get(AviatorProjectionEvent, event_id).status == "projected"
        assert first["projected"] == 1 and first["duplicate"] == 0
        assert replay["projected"] == 0 and replay["duplicate"] == 1
    finally:
        with factory.begin() as db:
            db.query(AviatorProjectionEvent).filter_by(event_id=event_id).delete()
            db.query(AviatorRedisRound).filter_by(round_id=round_id).delete()


@pytest.mark.asyncio
async def test_reclaimed_entry_is_projected_then_acked_once(monkeypatch):
    import json

    event = json.loads(_bet_event("evt-reclaimed"))
    payload = json.dumps(event)
    class RedisFake:
        def __init__(self):
            self.claims = 0
            self.acks = []

        async def xgroup_create(self, *args, **kwargs):
            return None

        async def xautoclaim(self, *args, **kwargs):
            self.claims += 1
            if self.claims == 1:
                return "0-0", [("2000-0", {"event": payload})], []
            raise asyncio.CancelledError

        async def xreadgroup(self, *args, **kwargs):
            return []

        async def xack(self, *args):
            self.acks.extend(args[2:])

    redis = RedisFake()
    persisted = []
    def persist_once(events, _engine_epoch):
        persisted.extend(events)
        return {"projected": 1}
    async def no_metrics(_redis):
        return {}
    monkeypatch.setattr(projection, "_persist_batch", persist_once)
    monkeypatch.setattr(projection, "update_projection_metrics", no_metrics)
    with pytest.raises(asyncio.CancelledError):
        await projection.consume_stream(redis, "replacement-consumer", 5)
    assert redis.claims == 2
    assert redis.acks == ["2000-0"]
    assert persisted == [("2000-0", payload)]
