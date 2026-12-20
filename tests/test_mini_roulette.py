"""Mini Roulette API, real RNG service, and Main Wallet integration."""
import base64
import hashlib
import json
import os
import secrets
import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.engine import make_url

from app.config import settings
from app.core.security import create_access_token
from app.core.websocket_manager import WebSocketManager
from app.models.mini_roulette import MiniRouletteRound
from app.models.outbox import OutboxEvent
from app.models.user import User
from app.models.wallet import Wallet, WalletHold, WalletLedger
from app.services import mini_roulette_service as service
from app.workers.outbox_relay import publish_one


ROOT = "/api/v1/mini-roulette"


@pytest.fixture
def rng(monkeypatch):
    database_url = os.environ.get("MINI_ROULETTE_RNG_DATABASE_URL")
    if not database_url:
        pytest.skip("Set MINI_ROULETTE_RNG_DATABASE_URL to a separate disposable local PostgreSQL test database.")
    database = make_url(database_url)
    main = make_url(os.environ["TEST_DATABASE_URL"])
    assert database.host in {"localhost", "127.0.0.1", "::1"}
    assert "test" in database.database and database.database != main.database
    token = secrets.token_urlsafe(32)
    monkeypatch.setenv("MINI_ROULETTE_RNG_SERVICE_TOKEN", token)
    for name in ("SIGNING_KEY", "ENCRYPTION_KEY"):
        monkeypatch.setenv("MINI_ROULETTE_RNG_" + name,
                           base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())
    # The service uses its own PostgreSQL store and real cryptographic
    # endpoints. Only HTTP transport is in-process.
    import importlib
    from services.mini_roulette_rng import app as rng_module
    rng = importlib.reload(rng_module)
    rng.Base.metadata.drop_all(rng.engine)
    rng.Base.metadata.create_all(rng.engine)
    with TestClient(rng.app) as rng_client:
        monkeypatch.setattr(service, "_RNG_CLIENT", rng_client)
        monkeypatch.setattr(settings, "MINI_ROULETTE_WAGERING_ENABLED", True)
        monkeypatch.setattr(settings, "MINI_ROULETTE_RNG_URL", "http://testserver")
        monkeypatch.setattr(settings, "MINI_ROULETTE_RNG_SERVICE_TOKEN", SecretStr(token))
        monkeypatch.setattr(settings, "MINI_ROULETTE_RNG_PUBLIC_KEY", rng.public_key)
        monkeypatch.setattr(settings, "OUTBOX_MINI_ROULETTE_ENABLED", True)
        assert rng_client.get("/health").status_code == 200
        yield rng_client
    rng.engine.dispose()


@pytest.fixture
def player(db_session):
    user = User(mobile=f"mr{uuid4().hex[:15]}", status="ACTIVE", role="PLAYER", age_verified=True)
    db_session.add(user)
    db_session.flush()
    user_id = user.id
    db_session.add(Wallet(user_id=user_id, cash_balance=Decimal("1000.00")))
    db_session.commit()
    return user_id, {"Authorization": f"Bearer {create_access_token(user_id)}"}


def call(client, method, path, headers=None, **kwargs):
    response = client.request(method, ROOT + path, headers=headers, **kwargs)
    assert response.status_code == 200, response.text
    return response.json()


def commit(client, headers, key=None):
    result = call(client, "POST", "/commitments",
                  {**headers, "Idempotency-Key": key or uuid4().hex})
    assert result["status"] == 200, result
    return result["data"]


def spin(client, headers, commitment, key, bets):
    return call(client, "POST", "/spins", {**headers, "Idempotency-Key": key}, json={
        "round_id": commitment["roundId"],
        "commitment_id": commitment["commitmentId"],
        "client_seed": "integration-client-seed-1234",
        "bets": bets,
    })


def test_missing_rng_disables_only_roulette(client, player, monkeypatch):
    _, headers = player
    monkeypatch.setattr(settings, "MINI_ROULETTE_WAGERING_ENABLED", True)
    monkeypatch.setattr(settings, "MINI_ROULETTE_RNG_URL", None)
    config = call(client, "GET", "/config")["data"]
    assert config["wagering_enabled"] is False
    assert config["unavailable_reason"]
    assert call(client, "POST", "/commitments",
                {**headers, "Idempotency-Key": uuid4().hex})["status"] == 503


def test_two_spins_wallet_proof_idempotency_and_outbox(client, db_session, player, rng):
    user_id, headers = player
    assert call(client, "GET", "/config")["data"]["wagering_enabled"]
    expected_balance = Decimal("1000.00")
    for _ in range(2):
        commitment = commit(client, headers)
        assert commitment["status"] == "COMMITTED"
        assert commit(client, headers)["roundId"] == commitment["roundId"]
        assert call(client, "GET", "/state", headers)["data"]["active_round"]["roundId"] == commitment["roundId"]
        key = uuid4().hex
        # Cover both colors to guarantee a payout while exercising an actual
        # win and loss on every cryptographically generated result.
        layout = [{"position_id": "red", "stake_minor": 1000},
                  {"position_id": "black", "stake_minor": 1000}]
        data = spin(client, headers, commitment, key, layout)
        assert data["status"] == 200, data
        round_data = data["data"]
        assert round_data["status"] == "SETTLED", round_data
        assert 1 <= round_data["winningNumber"] <= 12
        assert [bet["won"] for bet in round_data["bets"]].count(True) == 1
        assert round_data["grossPayoutMinor"] == 1940
        proof = call(client, "GET", f"/rounds/{commitment['roundId']}/proof", headers)["data"]
        assert hashlib.sha256(bytes.fromhex(proof["server_seed"])).hexdigest() == commitment["commitment"]
        assert service._verify_signed(proof)["number"] == round_data["winningNumber"]
        assert spin(client, headers, commitment, key, layout)["data"]["winningNumber"] == round_data["winningNumber"]
        expected_balance -= Decimal("0.60")
        state = call(client, "GET", "/state", headers)["data"]
        assert state["active_round"] is None
        assert Decimal(state["cash_balance"]) == expected_balance
        db_session.expire_all()
        wallet = db_session.scalar(select(Wallet).where(Wallet.user_id == user_id))
        assert wallet.cash_balance == expected_balance
        assert wallet.frozen_game == 0
        row = db_session.get(MiniRouletteRound, commitment["roundId"])
        assert db_session.get(WalletHold, row.wallet_hold_id).status == "SETTLED"
        ledger = db_session.scalars(select(WalletLedger).where(WalletLedger.reference_id == row.id)).all()
        assert len(ledger) == 4
        events = db_session.scalars(select(OutboxEvent).where(OutboxEvent.aggregate_id == row.id)).all()
        assert {event.event_type for event in events} == {"MINI_ROULETTE_RESULT", "MINI_ROULETTE_WALLET"}
        assert any(event.payload["message"]["type"] == "MR_ROUND_SETTLED"
                   for event in events if "type" in event.payload["message"])

    # Exercise the actual relay and gateway message dispatch. A recorded
    # transport stands in for Redis and the network socket in this test.
    from conftest import TestSessionLocal
    from unittest.mock import AsyncMock
    from app.workers.outbox_relay import REDIS_CHANNEL
    class Sink:
        messages = []
        def publish(self, channel, payload):
            assert channel == REDIS_CHANNEL
            self.messages.append(payload)
    sink = Sink()
    for _ in range(4):
        assert publish_one(TestSessionLocal, sink) == "sent"
    manager = WebSocketManager()
    manager._send_personal_local = AsyncMock()
    manager._broadcast_local = AsyncMock()
    async def dispatch():
        for payload in sink.messages:
            await manager._handle_pubsub_message(payload)
    asyncio.run(dispatch())
    assert manager._send_personal_local.await_count == 4
    assert manager._broadcast_local.await_count == 0
    assert all(call.args[0] == user_id for call in manager._send_personal_local.await_args_list)
    assert {json.loads(payload)["message"].get("type") or json.loads(payload)["message"].get("code")
            for payload in sink.messages} == {"MR_ROUND_SETTLED", "UPD_BALANCE"}


def test_concurrent_spin_retries_settle_once(client, db_session, player, rng):
    user_id, headers = player
    commitment = commit(client, headers)
    key = uuid4().hex
    bets = [{"position_id": "red", "stake_minor": 1000},
            {"position_id": "black", "stake_minor": 1000}]
    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(pool.map(lambda _: spin(client, headers, commitment, key, bets), range(2)))
    assert all(reply["status"] == 200 for reply in replies)
    results = [reply["data"] for reply in replies]
    assert all(result["status"] == "SETTLED" for result in results)
    assert results[0]["winningNumber"] == results[1]["winningNumber"]
    db_session.expire_all()
    wallet = db_session.scalar(select(Wallet).where(Wallet.user_id == user_id))
    assert wallet.cash_balance == Decimal("999.40")
    assert wallet.frozen_game == 0
    ledger = db_session.scalars(select(WalletLedger).where(
        WalletLedger.reference_id == commitment["roundId"])).all()
    assert len(ledger) == 4


def test_recovery_after_rng_outage_and_expiry(client, db_session, player, rng, monkeypatch):
    user_id, headers = player
    old = commit(client, headers)
    row = db_session.get(MiniRouletteRound, old["roundId"])
    row.commitment_expires_at = datetime.utcnow() - timedelta(seconds=1)
    db_session.commit()
    assert call(client, "GET", "/state", headers)["data"]["active_round"] is None
    commitment = commit(client, headers)
    assert commitment["roundId"] != old["roundId"]
    layout = [{"position_id": "red", "stake_minor": 1000}]
    key = uuid4().hex
    def unavailable(*args, **kwargs):
        raise httpx.ConnectError("simulated RNG network loss")
    with monkeypatch.context() as interrupted:
        interrupted.setattr(rng, "post", unavailable)
        accepted = spin(client, headers, commitment, key, layout)["data"]
        assert accepted["status"] == "ACCEPTED"
    db_session.expire_all()
    wallet = db_session.scalar(select(Wallet).where(Wallet.user_id == user_id))
    assert wallet.cash_balance == Decimal("990.00")
    assert wallet.frozen_game == Decimal("10.00")
    result = call(client, "GET", f"/rounds/{commitment['roundId']}", headers)["data"]
    assert result["status"] == "SETTLED"
    assert spin(client, headers, commitment, key, layout)["data"]["winningNumber"] == result["winningNumber"]
    state = call(client, "GET", "/state", headers)["data"]
    assert Decimal(state["cash_balance"]) == Decimal("990.00") + Decimal(result["grossPayout"])
    db_session.expire_all()
    assert db_session.scalar(select(Wallet).where(Wallet.user_id == user_id)).frozen_game == 0


def test_invalid_and_insufficient_stakes_do_not_reserve_wallet(client, db_session, player, rng):
    user_id, headers = player
    commitment = commit(client, headers)
    for stake in (99, 1000100, 200000):
        data = spin(client, headers, commitment, uuid4().hex,
                    [{"position_id": "straight:1", "stake_minor": stake}])
        assert data["status"] != 200, data
    db_session.expire_all()
    wallet = db_session.scalar(select(Wallet).where(Wallet.user_id == user_id))
    assert wallet.cash_balance == Decimal("1000.00")
    assert wallet.frozen_game == 0
    assert db_session.get(MiniRouletteRound, commitment["roundId"]).status == "COMMITTED"
