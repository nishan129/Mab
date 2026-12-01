import asyncio
import logging
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
import uuid

import pytest
from sqlalchemy.exc import OperationalError

from app.core.exceptions import BadRequestException
from app.database import verify_database_ready
from app.models.game import Game
from app.models.lottery import LotteryPeriod
from app.models.user import User
from app.models.wallet import Wallet
from app.schemas.lottery import LotteryHistoryItem, LotteryBetRequest
from app.services.lottery_service import LotteryService, _utc_epoch_ms
from app.workers import lottery_worker


def test_database_failure_logs_driver_exception_but_returns_generic_error(monkeypatch, caplog):
    class BrokenEngine:
        def connect(self):
            raise OperationalError("connect", {}, Exception("connection refused"))

    monkeypatch.setattr("app.database.engine", BrokenEngine())
    with caplog.at_level(logging.ERROR, logger="app.database"):
        with pytest.raises(RuntimeError) as error:
            verify_database_ready()
    assert str(error.value) == "Unable to connect to PostgreSQL. Verify DATABASE_URL and server availability."
    assert "OperationalError" in caplog.text
    assert "connection refused" in caplog.text


def test_worker_tick_failure_waits_at_least_one_second_and_continues(monkeypatch):
    sleeps = []

    class LockConnection:
        def execute(self, *_args):
            return None

        def commit(self):
            return None

    @contextmanager
    def leader(*_args):
        yield LockConnection()

    async def fail_to_thread(*_args):
        raise RuntimeError("tick failed")

    async def cancel_after_sleep(delay):
        sleeps.append(delay)
        raise asyncio.CancelledError

    async def noop():
        return None

    monkeypatch.setattr(lottery_worker, "settings_interval", lambda: 0.1)
    monkeypatch.setattr(lottery_worker, "advisory_leadership", leader)
    monkeypatch.setattr(lottery_worker.asyncio, "to_thread", fail_to_thread)
    monkeypatch.setattr(lottery_worker.asyncio, "sleep", cancel_after_sleep)
    monkeypatch.setattr(lottery_worker.ws_manager, "start", noop)
    monkeypatch.setattr(lottery_worker.ws_manager, "stop", noop)

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(lottery_worker.run())
    assert sleeps == [1.0]


def test_settlement_failure_isolated_by_period_id(db_session, monkeypatch, caplog):
    bad = LotteryService._new_period(db_session, "wingo_1min", int((datetime.utcnow() - timedelta(days=20)).timestamp()))
    good = LotteryService._new_period(db_session, "k3_1min", int((datetime.utcnow() - timedelta(days=20)).timestamp()))
    bad.end_time = datetime.utcnow() - timedelta(seconds=2)
    good.end_time = datetime.utcnow() - timedelta(seconds=1)
    db_session.commit()

    def settle(cls, session, period):
        if period.id == bad.id:
            raise ValueError("bad period fixture")
        period.status = "SETTLED"
        session.commit()
        return {"issueNumber": period.issue_number}

    monkeypatch.setattr(LotteryService, "_settle_period", classmethod(settle))
    with caplog.at_level(logging.ERROR, logger="app.services.lottery_service"):
        results = LotteryService.settle_expired_periods(db_session)

    assert results == [{"issueNumber": good.issue_number}]
    assert f"period_id={bad.id}" in caplog.text
    db_session.expire_all()
    assert db_session.get(LotteryPeriod, good.id).status == "SETTLED"
    assert db_session.get(LotteryPeriod, bad.id).status == "OPEN"


@pytest.mark.parametrize(("game_type", "bet_type", "selection"), [
    ("wingo_1min", "SIZE", "SMALL"),
    ("k3_1min", "SIZE", "SMALL"),
    ("5d_1min", "SUM_SIZE", "SMALL"),
])
def test_total_bet_is_capped_by_catalog_max_bet(db_session, game_type, bet_type, selection):
    user = User(mobile=f"919{uuid.uuid4().int % 10**9:09d}", nickname="Max wager", status="ACTIVE")
    db_session.add(user)
    db_session.flush()
    db_session.add(Wallet(user_id=user.id, cash_balance=Decimal("1000.00")))
    game = db_session.get(Game, game_type)
    assert game is not None
    game.max_bet = Decimal("50.00")
    db_session.commit()
    period = LotteryService._new_period(db_session, game_type, int((datetime.utcnow() + timedelta(days=160)).timestamp()))
    period.end_time = datetime.utcnow() + timedelta(minutes=1)
    db_session.commit()
    request = LotteryBetRequest(gameType=game_type, issueNumber=period.issue_number,
        betType=bet_type, betSelect=selection, amount="30.00", multiple=2)

    with pytest.raises(BadRequestException, match="maximum bet"):
        LotteryService.place_bet(db_session, user.id, request, f"max-wager-{uuid.uuid4().hex}")


def test_utc_epoch_serialization_does_not_depend_on_host_timezone():
    naive_utc = datetime(2026, 12, 1, 12, 0, tzinfo=None)
    aware_offset = datetime(2026, 12, 1, 17, 30, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    assert _utc_epoch_ms(naive_utc) == _utc_epoch_ms(aware_offset)


@pytest.mark.parametrize(("game_type", "numbers", "parity"), [
    ("wingo_1min", ["0", "9"], None),
    ("k3_1min", ["3", "18"], {"odd": 1, "even": 1}),
    ("5d_1min", ["0", "45"], {"odd": 1, "even": 1}),
])
def test_trend_uses_game_specific_number_and_parity_buckets(monkeypatch, game_type, numbers, parity):
    rows = [
        LotteryHistoryItem(issueNumber="1", number=int(numbers[0]), color="odd" if parity else "red", size="small", time="00:00:00"),
        LotteryHistoryItem(issueNumber="2", number=int(numbers[-1]), color="even" if parity else "green", size="big", time="00:01:00"),
    ]
    monkeypatch.setattr(LotteryService, "get_history", classmethod(lambda cls, _session, _game, limit=20: rows))
    trend = LotteryService.get_trend(None, game_type)
    assert set(trend["numbers"]) == ({str(n) for n in range(10)} if game_type.startswith("wingo") else
        {str(n) for n in (range(3, 19) if game_type.startswith("k3") else range(46))})
    assert trend["numbers"][numbers[0]] == 1
    assert trend["numbers"][numbers[-1]] == 1
    if parity:
        assert trend["parity"] == parity
        assert "colors" not in trend
    else:
        assert trend["colors"] == {"green": 1, "red": 1, "violet": 0}

