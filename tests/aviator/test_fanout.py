import asyncio
from datetime import datetime
from decimal import Decimal

import pytest
from sqlalchemy import BigInteger, Column, create_engine, event, insert
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models.aviator import AviatorBet
from app.models.aviator_redis import AviatorRedisRound
from app.models.wallet import Wallet
from app.services import aviator_games, aviator_engine


@pytest.fixture
def fanout_db(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
        poolclass=StaticPool)

    def install_statement_timestamp(dbapi_connection, _connection_record):
        dbapi_connection.create_function("statement_timestamp", 0,
            lambda: datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"))

    event.listen(engine, "connect", install_statement_timestamp)
    Wallet.__table__.create(engine)
    AviatorBet.__table__.create(engine)
    AviatorRedisRound.__table__.create(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with engine.begin() as conn:
        conn.execute(insert(AviatorRedisRound.__table__).values(round_id=123,
            server_seed_hash="a" * 64, client_seed="query-test", nonce=123,
            crash_point=Decimal("2.00"), state="RUNNING", betting_ends_at_ms=0))
        conn.execute(insert(Wallet.__table__), [
            {"user_id": user_id, "cash_balance": Decimal("100.00")}
            for user_id in (901, 902, 903)])
        conn.execute(insert(AviatorBet.__table__), [
            {"id": bet_id, "user_id": user_id, "round_id": 123, "panel": 1,
             "amount": Decimal("10.00"), "payout": Decimal("0.00"), "auto_bet": False,
             "status": "active", "wallet_mode": "main", "redis_registration_state": "registered",
             "created_at": datetime.utcnow()}
            for bet_id, user_id in ((1001, 901), (1002, 902))])
    monkeypatch.setattr(aviator_games, "SessionLocal", factory)
    yield engine
    engine.dispose()


@pytest.mark.asyncio
async def test_round_transition_uses_one_batched_personal_query(fanout_db, monkeypatch):
    queries = []

    def count_selects(_conn, _cursor, statement, _parameters, _context, _executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            queries.append(statement)

    event.listen(fanout_db, "before_cursor_execute", count_selects)
    sockets = [object(), object(), object(), object()]
    monkeypatch.setattr(aviator_games, "_connections", {
        sockets[0]: 901, sockets[1]: 901, sockets[2]: 902, sockets[3]: 903})
    monkeypatch.setattr(aviator_games, "_remember_round", lambda _snapshot: None)
    monkeypatch.setattr(aviator_games, "_broadcast", lambda _message: asyncio.sleep(0))
    personal = []

    async def capture_personal(_ws, message):
        personal.append(message)

    async def public_snapshot(_redis):
        return {"t": "state", "rid": 123, "round_id": 123, "phase": "flying",
            "phase_seq": 2, "server_time": 1800000000, "ts": 1800000000000,
            "k": 0.06, "wagering_enabled": False, "betting_closes_at_ms": 0}

    monkeypatch.setattr(aviator_games, "_send", capture_personal)
    monkeypatch.setattr(aviator_games, "_public_redis_state", public_snapshot)
    monkeypatch.setattr(aviator_games.ws_manager, "_redis", object())
    try:
        # Reproduce the former transition path: one shared public snapshot,
        # followed by a full SQL personal snapshot for each of two bettors.
        aviator_games._postgres_personal_state(None)
        aviator_games._postgres_personal_state(901)
        aviator_games._postgres_personal_state(902)
        before_query_count = len(queries)
        queries.clear()
        await aviator_games._aviator_fanout_event({"t": "start", "rid": 123})
    finally:
        event.remove(fanout_db, "before_cursor_execute", count_selects)

    assert before_query_count == 10
    assert len(queries) == 1
    assert len(personal) == 3  # One DB result per bettor, sent to that user's local sockets.
    assert {message["mine"][0]["id"] for message in personal} == {1001, 1002}
    assert all(message["mine"] for message in personal)


@pytest.mark.asyncio
async def test_pubsub_reconnect_resyncs_every_time_from_current_snapshot(monkeypatch):
    class RedisFake:
        version = 1

    redis = RedisFake()
    snapshots = []
    personal_syncs = []

    async def public_snapshot(_redis):
        return {"t": "state", "rid": redis.version, "phase": "waiting",
            "phase_seq": redis.version, "round_id": redis.version,
            "server_time": redis.version}

    async def capture_broadcast(snapshot):
        snapshots.append(snapshot)

    async def capture_personal(snapshot):
        personal_syncs.append(snapshot)

    monkeypatch.setattr(aviator_games.ws_manager, "_redis", redis)
    monkeypatch.setattr(aviator_games, "_public_redis_state", public_snapshot)
    monkeypatch.setattr(aviator_games, "_remember_round", lambda _snapshot: None)
    monkeypatch.setattr(aviator_games, "_broadcast", capture_broadcast)
    monkeypatch.setattr(aviator_games, "_sync_local_bet_states", capture_personal)

    await aviator_games._resync_aviator_clients()
    redis.version = 2
    await aviator_games._resync_aviator_clients()

    assert [snapshot["rid"] for snapshot in snapshots] == [1, 2]
    assert [snapshot["rid"] for snapshot in personal_syncs] == [1, 2]


@pytest.mark.asyncio
async def test_event_subscriber_calls_resync_callback_after_reconnect():
    connected_twice = asyncio.Event()

    class PubSubFake:
        def __init__(self, index):
            self.index = index

        async def subscribe(self, _channel):
            return None

        async def listen(self):
            if self.index == 1:
                raise ConnectionError("simulated lost subscription")
            await asyncio.Future()
            yield {}

        async def aclose(self):
            return None

    class RedisFake:
        def __init__(self):
            self.subscriptions = 0

        def pubsub(self):
            self.subscriptions += 1
            return PubSubFake(self.subscriptions)

    calls = 0

    async def resync(_event):
        nonlocal calls
        calls += 1
        if calls == 2:
            connected_twice.set()

    task = asyncio.create_task(aviator_engine._subscribe(RedisFake(),
        lambda _event: asyncio.sleep(0), on_connected=resync))
    try:
        await asyncio.wait_for(connected_twice.wait(), timeout=3)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    assert calls == 2
