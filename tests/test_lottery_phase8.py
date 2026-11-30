from datetime import datetime, timedelta
from decimal import Decimal
import uuid

import pytest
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


def test_current_period_request_lazily_settles_expired_period(db_session):
    period = _period(db_session)
    period.end_time = datetime.utcnow() - timedelta(seconds=1)
    db_session.commit()

    LotteryService.get_period_response(db_session, period.game_type)
    db_session.refresh(period)
    assert period.status == "SETTLED"
    assert period.server_seed and period.seed_commitment
    assert LotteryService.settle_expired_periods(db_session, period.game_type) == []


def test_history_request_lazily_settles_expired_period(db_session):
    period = _period(db_session, days=151)
    period.end_time = datetime.utcnow() - timedelta(seconds=1)
    db_session.commit()

    history = LotteryService.get_history(db_session, period.game_type)
    assert any(item.issueNumber == period.issue_number for item in history)
    db_session.refresh(period)
    assert period.status == "SETTLED"


def test_bet_request_settles_expired_issue_before_rejecting_late_bet(db_session):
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
    assert period.status == "SETTLED"
    assert bet.status in {"WON", "LOST"}


def test_cron_tick_requires_secret_and_returns_sanitized_summary(client, monkeypatch):
    monkeypatch.setattr(settings, "LOTTERY_CRON_SECRET", SecretStr("phase8-cron-test-secret"))
    assert client.post("/api/v1/lottery/cron/tick").status_code == 401
    assert client.post("/api/v1/lottery/cron/tick", headers={"X-Cron-Secret": "wrong"}).status_code == 401

    response = client.get("/api/v1/lottery/cron/tick",
        headers={"Authorization": "Bearer phase8-cron-test-secret"})
    assert response.status_code == 200
    assert response.json()["data"]["status"] == "ok"
    assert "serverSeed" not in response.text
