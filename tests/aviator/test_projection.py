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
    result = projection._persist_batch([("1000-0", raw), ("1000-0", raw)])
    with projection_db() as db:
        assert db.execute(select(AviatorRedisWallet.balance_minor)
            .where(AviatorRedisWallet.user_id == 901)).scalar_one() == 900
        assert db.query(AviatorRedisWalletLedger).count() == 1
        assert db.query(AviatorProjectionEvent).one().status == "projected"
    assert result["projected"] == 1
    assert result["duplicate"] == 1


def test_main_wallet_projection_records_history_without_touching_virtual_balance(projection_db):
    import json
    event = json.loads(_bet_event("evt-main"))
    event.update(event_id="evt-main", bet_id="-4002", wallet_mode="main")
    projection._persist_batch([("1002-0", json.dumps(event))])
    with projection_db() as db:
        assert db.execute(select(AviatorRedisWallet.balance_minor)
            .where(AviatorRedisWallet.user_id == 901)).scalar_one() == 1000
        assert db.query(AviatorRedisWalletLedger).count() == 0
        assert db.get(AviatorRedisBet, -4002).status == "pending"


def test_projection_rejects_stale_epoch_and_records_disposition(projection_db):
    projection._persist_batch([("1001-0", _bet_event("evt-stale", epoch=4))])
    with projection_db() as db:
        event = db.get(AviatorProjectionEvent, "evt-stale")
        assert event.status == "stale_epoch"
        assert db.query(AviatorRedisWalletLedger).count() == 0
        assert db.get(AviatorRedisWallet, 901).balance_minor == 1000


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
    first = projection._persist_batch([(stream_id, payload)])
    replay = projection._persist_batch([(stream_id, payload)])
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
    def persist_once(events):
        persisted.extend(events)
        return {"projected": 1}
    async def no_metrics(_redis):
        return {}
    monkeypatch.setattr(projection, "_persist_batch", persist_once)
    monkeypatch.setattr(projection, "update_projection_metrics", no_metrics)
    with pytest.raises(asyncio.CancelledError):
        await projection.consume_stream(redis, "replacement-consumer")
    assert redis.claims == 2
    assert redis.acks == ["2000-0"]
    assert persisted == [("2000-0", payload)]
