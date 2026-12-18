import json
from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select

from conftest import TestSessionLocal, test_engine
from app.core.exceptions import BadRequestException
from app.models.lottery import LotteryBet, LotteryPeriod
from app.models.user import User
from app.models.wallet import Wallet, WalletLedger
from app.random_utils import randbelow
from app.schemas.lottery import LotteryBetRequest
from app.services.lottery_service import LotteryService
from app.services.wallet_ledger_service import WalletLedgerService


def _period(game_type, *, number, extra, color="odd", size="small"):
    return SimpleNamespace(
        game_type=game_type,
        result_number=number,
        result_color=color,
        result_size=size,
        extra_data=json.dumps(extra),
    )


def test_randbelow_rejects_biased_tail():
    # For upper=10, one byte values 250..255 must be discarded.
    values = iter([250, 9])
    assert randbelow(10, lambda: next(values)) == 9


def test_draw_int_is_deterministic_and_within_bounds():
    args = ("a1" * 32, "wingo_1min", "202611300001", "number", 10)
    result = LotteryService._draw_int(*args)
    assert result == LotteryService._draw_int(*args)
    assert 0 <= result < 10
    with pytest.raises(ValueError):
        LotteryService._draw_int(*args[:-1], 0)


@pytest.mark.parametrize("total", range(3, 19))
def test_k3_total_classification_boundaries(total):
    period = _period("k3_1min", number=total, extra={"dice": [1, 1, 1]})
    assert LotteryService._matches_selection("TOTAL", str(total), period)
    assert not LotteryService._matches_selection("TOTAL", str(total - 1), period)
    # Triples never win size/parity, including the boundary totals 3 and 18.
    assert not LotteryService._matches_selection("SIZE", "SMALL", period)
    assert not LotteryService._matches_selection("SIZE", "BIG", period)
    assert not LotteryService._matches_selection("PARITY", "ODD", period)
    assert not LotteryService._matches_selection("PARITY", "EVEN", period)


@pytest.mark.parametrize("dice,expected", [
    ([1, 1, 2], ("SMALL", "EVEN", True, False, False)),
    ([1, 2, 6], ("SMALL", "ODD", False, False, True)),
    ([2, 3, 6], ("BIG", "ODD", False, False, True)),
    ([3, 5, 6], ("BIG", "EVEN", False, False, True)),
    ([6, 6, 6], (None, None, False, True, False)),
])
def test_k3_market_classification(dice, expected):
    total = sum(dice)
    size, parity, pair, triple, different = expected
    period = _period("k3_1min", number=total, extra={"dice": dice})
    if size:
        assert LotteryService._matches_selection("SIZE", size, period)
        assert not LotteryService._matches_selection("SIZE", "BIG" if size == "SMALL" else "SMALL", period)
    if parity:
        assert LotteryService._matches_selection("PARITY", parity, period)
        assert not LotteryService._matches_selection("PARITY", "ODD" if parity == "EVEN" else "EVEN", period)
    assert LotteryService._matches_selection("TWO_SAME", "ANY", period) is pair
    assert LotteryService._matches_selection("THREE_SAME", "ANY", period) is triple
    assert LotteryService._matches_selection("DIFFERENT", "ANY", period) is different


@pytest.mark.parametrize("dice,size,parity", [([1, 3, 6], "SMALL", "EVEN"), ([2, 3, 6], "BIG", "ODD")])
def test_k3_size_and_parity_boundary(dice, size, parity):
    period = _period("k3_1min", number=sum(dice), extra={"dice": dice})
    assert LotteryService._matches_selection("SIZE", size, period)
    assert LotteryService._matches_selection("PARITY", parity, period)


@pytest.mark.parametrize("digits", [
    [0, 0, 0, 0, 0], [4, 4, 4, 4, 4], [4, 4, 4, 5, 5],
    [4, 4, 5, 5, 5], [5, 5, 5, 5, 5], [9, 9, 9, 9, 9],
])
def test_5d_sum_size_boundaries(digits):
    total = sum(digits)
    period = _period("5d_1min", number=total, extra={"digits": digits})
    assert LotteryService._matches_selection("SUM_SIZE", "SMALL" if total <= 22 else "BIG", period)
    assert not LotteryService._matches_selection("SUM_SIZE", "BIG" if total <= 22 else "SMALL", period)
    assert LotteryService._matches_selection("SUM_PARITY", "ODD" if total % 2 else "EVEN", period)
    for pos, value in zip("ABCDE", digits):
        assert LotteryService._matches_selection("POSITION_NUMBER", f"{pos}:{value}", period)
        assert LotteryService._matches_selection("POSITION_SIZE", f"{pos}:{'LOW' if value <= 4 else 'HIGH'}", period)
        assert LotteryService._matches_selection("POSITION_PARITY", f"{pos}:{'ODD' if value % 2 else 'EVEN'}", period)


def test_k3_and_5d_generated_results_are_in_range_and_classified():
    for index in range(50):
        seed = f"{index:064x}"
        k3 = LotteryService._draw_result(SimpleNamespace(game_type="k3_1min", issue_number=f"K{index}", server_seed=seed))
        dice = json.loads(k3["extra"])["dice"]
        assert len(dice) == 3 and all(1 <= face <= 6 for face in dice)
        assert k3["number"] == sum(dice)
        assert k3["size"] == ("small" if sum(dice) <= 10 else "big")
        assert k3["color"] == ("odd" if sum(dice) % 2 else "even")

        five_d = LotteryService._draw_result(SimpleNamespace(game_type="5d_1min", issue_number=f"D{index}", server_seed=seed))
        digits = json.loads(five_d["extra"])["digits"]
        assert len(digits) == 5 and all(0 <= digit <= 9 for digit in digits)
        assert five_d["number"] == sum(digits)
        assert five_d["size"] == ("small" if sum(digits) <= 22 else "big")
        assert five_d["color"] == ("odd" if sum(digits) % 2 else "even")


def test_lottery_period_unique_issue_and_rollover(db_session):
    start_ts = 1790000010
    first = LotteryService._new_period(db_session, "wingo_1min", start_ts)
    same_window = LotteryService._new_period(db_session, "wingo_1min", start_ts)
    later = LotteryService._new_period(db_session, "wingo_1min", start_ts + 60)
    assert same_window.id == first.id
    assert later.issue_number != first.issue_number
    assert db_session.execute(select(LotteryPeriod).where(
        LotteryPeriod.game_type == "wingo_1min", LotteryPeriod.issue_number == first.issue_number
    )).scalars().all().__len__() == 1


def test_lottery_bet_debit_settlement_and_payout(db_session):
    user = User(mobile=f"919{uuid.uuid4().int % 10**9:09d}", nickname="Lottery tester", status="ACTIVE")
    db_session.add(user)
    db_session.flush()
    wallet = Wallet(user_id=user.id, cash_balance=Decimal("100.00"))
    db_session.add(wallet)
    db_session.commit()
    period = LotteryService._new_period(db_session, "wingo_1min", int((datetime.utcnow() + timedelta(days=100)).timestamp()))
    period.start_time = datetime.utcnow() - timedelta(minutes=1)
    period.end_time = datetime.utcnow() + timedelta(minutes=1)
    db_session.commit()
    assert period.status == "OPEN"
    assert (period.end_time - datetime.utcnow()).total_seconds() > 5
    period.start_time = datetime.utcnow() - timedelta(minutes=1)
    period.end_time = datetime.utcnow() + timedelta(minutes=1)
    period.server_seed = "ab" * 32
    period.seed_commitment = LotteryService._seed_commitment(period.server_seed)
    winning_number = LotteryService._draw_int(period.server_seed, period.game_type, period.issue_number, "number", 10)
    db_session.commit()

    request = LotteryBetRequest(gameType="wingo_1min", issueNumber=period.issue_number,
        betType="NUMBER", betSelect=str(winning_number), amount="10.00", multiple=1)
    placed = LotteryService.place_bet(db_session, user.id, request, "phase6-lottery-bet-key-0001")
    bet = db_session.get(LotteryBet, placed.betId)
    assert Decimal(wallet.cash_balance) == Decimal("90.00")
    assert bet.status == "PENDING"

    # Settle after expiry; the committed deterministic draw matches the wager.
    period.end_time = datetime.utcnow() - timedelta(seconds=1)
    db_session.flush()  # The settlement lock re-reads the expiry from PostgreSQL.
    result = LotteryService._settle_period(db_session, period)
    assert result["serverSeed"] == period.server_seed
    assert bet.status == "WON"
    assert Decimal(wallet.cash_balance) == Decimal("178.20")
    entries = db_session.execute(select(WalletLedger).where(
        WalletLedger.user_id == user.id
    )).scalars().all()
    assert {entry.entry_type for entry in entries} == {"BET_DEBIT", "BET_PAYOUT"}
    assert WalletLedgerService.reconcile(db_session, wallet.id)[0]["mismatches"] == {}


def test_ledger_reconciliation_detects_balance_drift(db_session):
    user = User(mobile=f"919{uuid.uuid4().int % 10**9:09d}", nickname="Ledger tester", status="ACTIVE")
    db_session.add(user)
    db_session.flush()
    wallet = Wallet(user_id=user.id, cash_balance=Decimal("50.00"))
    db_session.add(wallet)
    db_session.commit()
    WalletLedgerService.post(db_session, wallet.id, "cash_balance", Decimal("10.00"), "ADMIN_ADJUST",
        transaction_id="phase6-ledger-reconcile", idempotency_key="phase6-ledger-reconcile")
    db_session.commit()
    wallet.cash_balance = Decimal("61.00")
    db_session.commit()
    report = WalletLedgerService.reconcile(db_session, wallet.id)[0]
    assert report["mismatches"]["cash_balance"] == {
        "wallet": Decimal("61.00"), "ledger": Decimal("60.00")
    }


def test_duplicate_idempotency_key_does_not_double_debit(db_session):
    user = User(mobile=f"919{uuid.uuid4().int % 10**9:09d}", nickname="Retry tester", status="ACTIVE")
    db_session.add(user)
    db_session.flush()
    wallet = Wallet(user_id=user.id, cash_balance=Decimal("100.00"))
    db_session.add(wallet)
    db_session.commit()
    period = LotteryService._new_period(db_session, "wingo_1min", int((datetime.utcnow() + timedelta(days=101)).timestamp()))
    period.start_time = datetime.utcnow() - timedelta(minutes=1)
    period.end_time = datetime.utcnow() + timedelta(minutes=1)
    db_session.commit()
    assert period.status == "OPEN"
    assert (period.end_time - datetime.utcnow()).total_seconds() > 5
    request = LotteryBetRequest(gameType="wingo_1min", issueNumber=period.issue_number,
        betType="SIZE", betSelect="SMALL", amount="10.00")
    first = LotteryService.place_bet(db_session, user.id, request, "phase6-retryable-key-0001")
    again = LotteryService.place_bet(db_session, user.id, request, "phase6-retryable-key-0001")
    assert first.betId == again.betId
    assert Decimal(wallet.cash_balance) == Decimal("90.00")
    assert db_session.execute(select(WalletLedger).where(WalletLedger.wallet_id == wallet.id)).scalars().all().__len__() == 1


@pytest.mark.skipif(test_engine.dialect.name != "postgresql", reason="Concurrent row-lock test requires PostgreSQL")
def test_concurrent_bets_cannot_overdraw_same_wallet(db_session):
    user = User(mobile=f"919{uuid.uuid4().int % 10**9:09d}", nickname="Concurrency tester", status="ACTIVE")
    db_session.add(user)
    db_session.flush()
    wallet = Wallet(user_id=user.id, cash_balance=Decimal("100.00"))
    db_session.add(wallet)
    period = LotteryService._new_period(db_session, "wingo_1min", int((datetime.utcnow() + timedelta(days=102)).timestamp()))
    period.start_time = datetime.utcnow() - timedelta(minutes=1)
    period.end_time = datetime.utcnow() + timedelta(minutes=1)
    user_id, issue_number = user.id, period.issue_number
    db_session.commit()

    def wager(key):
        with TestSessionLocal() as session:
            request = LotteryBetRequest(gameType="wingo_1min", issueNumber=issue_number,
                betType="SIZE", betSelect="SMALL", amount="80.00")
            try:
                LotteryService.place_bet(session, user_id, request, key)
                return "placed"
            except BadRequestException:
                session.rollback()
                return "rejected"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(wager, ["phase6-concurrent-key-0001", "phase6-concurrent-key-0002"]))
    assert sorted(outcomes) == ["placed", "rejected"]
    db_session.refresh(wallet)
    assert wallet.cash_balance >= 0


@pytest.mark.parametrize("closed_status", ["SEALED", "SETTLED"])
def test_insufficient_balance_closed_period_and_invalid_selection(db_session, closed_status):
    user = User(mobile=f"919{uuid.uuid4().int % 10**9:09d}", nickname="Low balance", status="ACTIVE")
    db_session.add(user)
    db_session.flush()
    db_session.add(Wallet(user_id=user.id, cash_balance=Decimal("1.00")))
    db_session.commit()
    period = LotteryService._new_period(db_session, "wingo_1min", int((datetime.utcnow() + timedelta(days=103)).timestamp()))
    period.start_time = datetime.utcnow() - timedelta(minutes=1)
    period.end_time = datetime.utcnow() + timedelta(minutes=1)
    db_session.commit()
    request = LotteryBetRequest(gameType="wingo_1min", issueNumber=period.issue_number,
        betType="NUMBER", betSelect="11", amount="10.00")
    with pytest.raises(BadRequestException):
        LotteryService.place_bet(db_session, user.id, request, "phase6-invalid-selection-key")
    request.betSelect = "1"
    with pytest.raises(BadRequestException):
        LotteryService.place_bet(db_session, user.id, request, "phase6-insufficient-funds-key")
    period.status = closed_status
    db_session.commit()
    request.amount = Decimal("1.00")
    with pytest.raises(BadRequestException):
        LotteryService.place_bet(db_session, user.id, request, "phase6-sealed-period-key")
