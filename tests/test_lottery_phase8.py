import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from decimal import Decimal
from threading import Barrier

import pytest
from conftest import TestSessionLocal, test_engine
from pydantic import SecretStr
from sqlalchemy import event, select

from app.config import settings
from app.core.exceptions import BadRequestException
from app.models.lottery import LotteryBet, LotteryPeriod
from app.models.outbox import OutboxEvent
from app.models.user import User
from app.models.wallet import Wallet, WalletLedger
from app.schemas.lottery import LotteryBetRequest
from app.services.lottery_service import LotteryService
from app.services.wallet_ledger_service import WalletLedgerService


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


def test_cron_tick_requires_secret_and_returns_sanitized_summary(client, db_session, monkeypatch):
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
    assert response.status_code == 405
    assert db_session.query(LotteryPeriod).count() == 0
    assert "serverSeed" not in response.text


@pytest.mark.skipif(test_engine.dialect.name != "postgresql", reason="Advisory and row-lock concurrency requires PostgreSQL")
@pytest.mark.parametrize("settlers,outbox", [(2, False), (10, False), (10, True)])
def test_concurrent_settlement_pays_expired_period_once(db_session, monkeypatch, settlers, outbox):
    monkeypatch.setattr(settings, "OUTBOX_LOTTERY_SETTLEMENT_ENABLED", outbox)
    user = User(mobile=f"919{uuid.uuid4().int % 10**9:09d}", nickname="Concurrent settlement", status="ACTIVE")
    db_session.add(user)
    db_session.flush()
    wallet = Wallet(user_id=user.id)
    db_session.add(wallet)
    db_session.flush()
    WalletLedgerService.credit(db_session, wallet.id, "cash_balance", Decimal("100.00"),
                               "OPENING_BALANCE", "settlement-test-opening")
    period = _period(db_session, days=153)
    draw = LotteryService._draw_result(period)

    def place(kind, selection):
        request = LotteryBetRequest(gameType=period.game_type, issueNumber=period.issue_number,
                                    betType=kind, betSelect=str(selection), amount="10.00")
        return LotteryService.place_bet(db_session, user.id, request, uuid.uuid4().hex).betId

    number_win = place("NUMBER", draw["number"])
    size_win = place("SIZE", draw["size"])
    loss = place("NUMBER", (draw["number"] + 1) % 10)
    assert wallet.cash_balance == Decimal("70.00")
    period_id, wallet_id = period.id, wallet.id
    period.end_time = datetime.utcnow() - timedelta(seconds=1)
    db_session.commit()
    ready = Barrier(settlers, timeout=10)

    def settle_once(_):
        with TestSessionLocal() as session:
            # All sessions must cache OPEN before any of them can acquire the lock.
            preloaded = session.get(LotteryPeriod, period_id)
            assert preloaded.status == "OPEN"
            ready.wait()
            return LotteryService._settle_period(session, preloaded)

    with ThreadPoolExecutor(max_workers=settlers) as pool:
        outcomes = list(pool.map(settle_once, range(settlers)))
    db_session.expire_all()
    assert period.status == "SETTLED"
    bets = db_session.scalars(select(LotteryBet).where(LotteryBet.period_id == period_id)).all()
    assert {bet.id: (bet.status, bet.win_amount) for bet in bets} == {
        number_win: ("WON", Decimal("88.20")), size_win: ("WON", Decimal("19.60")),
        loss: ("LOST", Decimal("0.00")),
    }
    entries = db_session.scalars(select(WalletLedger).where(WalletLedger.wallet_id == wallet_id)).all()
    payouts = [row for row in entries if row.entry_type == "BET_PAYOUT"]
    assert len(payouts) == 2
    assert all(row.reference_type == "LOTTERY_BET" and row.field == "cash_balance" for row in payouts)
    assert {row.reference_id: row.amount for row in payouts} == {
        str(number_win): Decimal("88.20"), str(size_win): Decimal("19.60"),
    }
    assert wallet.cash_balance == sum(row.amount for row in entries) == Decimal("177.80")
    assert db_session.query(OutboxEvent).filter_by(event_type="LOTTERY_RESULT").count() == int(outbox)
    results = [result for result in outcomes if result is not None]
    assert len(results) == 1
    assert results[0]["issueNumber"] == period.issue_number
