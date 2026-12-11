from datetime import datetime, timedelta

import pytest

from app.config import settings
from app.services.lottery_service import LotteryService
from app.workers.scheduler_ownership import lottery_owner_matches


def test_owner_switch_selects_exactly_one_scheduler():
    for selected in ("vercel", "render", "worker"):
        active = [owner for owner in ("vercel", "render", "worker")
                  if lottery_owner_matches(selected, owner)]
        assert active == [selected]
    assert not any(lottery_owner_matches("off", owner)
                   for owner in ("vercel", "render", "worker"))


def test_duplicate_tick_settles_a_period_once(db_session, monkeypatch):
    monkeypatch.setattr(settings, "OUTBOX_ENABLED", False)
    period = LotteryService._new_period(db_session, "wingo_1min", int((datetime.utcnow() - timedelta(days=2)).timestamp()))
    period.end_time = datetime.utcnow() - timedelta(seconds=2)
    db_session.commit()

    first_tick = LotteryService.settle_expired_periods(db_session)
    second_tick = LotteryService.settle_expired_periods(db_session)

    assert len(first_tick) == 1
    assert second_tick == []
    db_session.refresh(period)
    assert period.status == "SETTLED"


def test_missed_tick_is_recovered_by_next_scan(db_session, monkeypatch):
    monkeypatch.setattr(settings, "OUTBOX_ENABLED", False)
    period = LotteryService._new_period(
        db_session, "k3_1min", int((datetime.utcnow() - timedelta(days=3)).timestamp()))
    period.end_time = datetime.utcnow() - timedelta(minutes=3)
    db_session.commit()

    results = LotteryService.settle_expired_periods(db_session)

    assert len(results) == 1
    db_session.refresh(period)
    assert period.status == "SETTLED"
