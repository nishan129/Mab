from datetime import datetime, timedelta
from decimal import Decimal
import uuid
from sqlalchemy import event
from conftest import test_engine

import pytest
from concurrent.futures import ThreadPoolExecutor
from conftest import TestSessionLocal, test_engine
from pydantic import SecretStr

from app.config import settings
from app.core.exceptions import BadRequestException
from app.models.lottery import LotteryBet, LotteryPeriod
from app.models.user import User
from app.models.wallet import Wallet
from app.schemas.lottery import LotteryBetRequest
from app.services.lottery_service import LotteryService


def _period(db_session, game_type="wingo_1min", days=150):
    start_ts = int((datetime.utcnow() + timedelta(days=days)).timestamp())
    period = LotteryService._new_period(db_session, game_type, start_ts)
    period.start_time = datetime.utcnow() - timedelta(minutes=1)
    period.end_time = datetime.utcnow() + timedelta(minutes=1)
    db_session.commit()
    return period


def test_current_period_read_does_not_write_or_settle(db_session, monkeypatch):
    period = _period(db_session)
    period.end_time = datetime.utcnow() - timedelta(seconds=1)
    db_session.commit()
    monkeypatch.setattr(LotteryService, "_period_window", classmethod(
        lambda cls, game_type, now_ts=None: (60, period.start_time, period.end_time, period.issue_number)))
    writes = []
    def capture(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE")):
            writes.append(statement)
    event.listen(test_engine, "before_cursor_execute", capture)
    response = LotteryService.get_period_response(db_session, period.game_type)
    event.remove(test_engine, "before_cursor_execute", capture)
    db_session.refresh(period)
    assert response.status == "SETTLING"
    assert period.status == "OPEN"
    assert period.server_seed and period.seed_commitment
    assert writes == []


def test_history_read_does_not_write_or_settle_expired_period(db_session):
    period = _period(db_session, days=151)
    period.end_time = datetime.utcnow() - timedelta(seconds=1)
    db_session.commit()

    writes = []
    def capture(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE")):
            writes.append(statement)
    event.listen(test_engine, "before_cursor_execute", capture)
    history = LotteryService.get_history(db_session, period.game_type)
    event.remove(test_engine, "before_cursor_execute", capture)
    assert not any(item.issueNumber == period.issue_number for item in history)
    db_session.refresh(period)
    assert period.status == "OPEN"
    assert writes == []


def test_bet_request_rejects_expired_issue_without_settling_it(db_session):
    user = User(mobile=f"919{uuid.uuid4().int % 10**9:09d}", nickname="Lazy settlement", status="ACTIVE")
    db_session.add(user)
    db_session.flush()
    db_session.add(Wallet(user_id=user.id, cash_balance=Decimal("100.00")))
    db_session.commit()
    period = _period(db_session, days=152)
    request = LotteryBetRequest(gameType=period.game_type, issueNumber=period.issue_number,
        betType="SIZE", betSelect="SMALL", amount="10.00")
    placed = LotteryService.place_bet(db_session, user.id, request, "phase8-before-expiry-key-01")
    period.end_time = datetime.utcnow() - timedelta(seconds=1)
    db_session.commit()

    with pytest.raises(BadRequestException, match="sealed"):
        LotteryService.place_bet(db_session, user.id, request, "phase8-after-expiry-key-01")
    db_session.refresh(period)
    bet = db_session.get(LotteryBet, placed.betId)
    assert period.status == "OPEN"
    assert bet.status == "PENDING"


def test_cron_tick_requires_secret_and_returns_sanitized_summary(client, monkeypatch):
    monkeypatch.setattr(settings, "LOTTERY_CRON_SECRET", SecretStr("phase8-cron-test-secret"))
    assert client.post("/api/v1/lottery/cron/tick").status_code == 401
    assert client.post("/api/v1/lottery/cron/tick", headers={"X-Cron-Secret": "wrong"}).status_code == 401

    monkeypatch.setattr(settings, "LOTTERY_TICK_OWNER", "vercel")
    ignored = client.post("/api/v1/lottery/cron/tick", headers={
        "X-Cron-Secret": "phase8-cron-test-secret", "X-Scheduler-Owner": "render"})
    assert ignored.status_code == 200
    assert ignored.json()["data"]["status"] == "owner_mismatch"

    response = client.get("/api/v1/lottery/cron/tick",
        headers={"Authorization": "Bearer phase8-cron-test-secret"})
    assert response.status_code == 200
    assert response.json()["data"]["status"] == "ok"
    assert "serverSeed" not in response.text


@pytest.mark.skipif(test_engine.dialect.name != "postgresql", reason="Advisory and row-lock concurrency requires PostgreSQL")
def test_concurrent_settlement_pays_expired_period_once(db_session):
    user = User(mobile=f"919{uuid.uuid4().int % 10**9:09d}", nickname="Concurrent settlement", status="ACTIVE")
    db_session.add(user)
    db_session.flush()
    wallet = Wallet(user_id=user.id, cash_balance=Decimal("0.00"))
    period = _period(db_session, days=153)
    draw = LotteryService._draw_result(period)
    bet = LotteryBet(user_id=user.id, period_id=period.id, game_type=period.game_type,
        issue_number=period.issue_number, bet_type="NUMBER", bet_select=str(draw["number"]),
        bet_amount=Decimal("10.00"), multiple=1, fee_amount=Decimal("0.20"),
        net_amount=Decimal("9.80"), status="PENDING")
    period.end_time = datetime.utcnow() - timedelta(seconds=1)
    db_session.add_all([wallet, bet])
    db_session.commit()
    period_id, bet_id, user_id = period.id, bet.id, user.id

    def settle_once():
        with TestSessionLocal() as session:
            locked_period = session.get(LotteryPeriod, period_id)
            return LotteryService._settle_period(session, locked_period)

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: settle_once(), range(2)))
    assert sum(result is not None for result in outcomes) == 1
    db_session.expire_all()
    settled_bet = db_session.get(LotteryBet, bet_id)
    settled_wallet = db_session.query(Wallet).filter(Wallet.user_id == user_id).one()
    assert settled_bet.status == "WON"
    assert settled_wallet.cash_balance == Decimal("88.20")
