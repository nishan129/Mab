from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models.aviator import AviatorAction, AviatorBet
from app.models.aviator_redis import AviatorEngineEpoch, AviatorRedisRound
from app.models.user import User
from app.models.wallet import Wallet, WalletEntryType, WalletLedger
from app.services import aviator_persistence
from app.services.wallet_ledger_service import WalletLedgerService


@pytest.fixture
def recovery_player():
    from conftest import test_engine
    from sqlalchemy.orm import sessionmaker
    import uuid

    factory = sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)
    round_id = 1 + uuid.uuid4().int % 1_000_000_000
    with factory.begin() as db:
        user = User(mobile=f"avrc{uuid.uuid4().hex[:12]}", nickname="Recovery test",
            role="PLAYER", status="ACTIVE", age_verified=True, state="Maharashtra")
        db.add(user)
        db.flush()
        wallet = Wallet(user_id=user.id, cash_balance=Decimal("10000.00"))
        db.add(wallet)
        round_row = AviatorRedisRound(round_id=round_id, server_seed_hash="a" * 64,
            client_seed="recovery-test", nonce=round_id, crash_point=Decimal("2.00"),
            state="BETTING", betting_ends_at_ms=0)
        db.add(round_row)
        db.flush()
        db.add(WalletLedger(user_id=user.id, wallet_id=wallet.id,
            transaction_id=f"recovery-opening-{user.id}", field="cash_balance",
            entry_type=WalletEntryType.DEPOSIT.value, amount=Decimal("10000.00"),
            balance_before=Decimal("0.00"), balance_after=Decimal("10000.00"),
            idempotency_key=f"recovery-opening-key-{user.id}"))
        user_id = user.id
    yield factory, user_id, round_id


def _stuck_queued_bet(factory, user_id, round_id):
    with factory.begin() as db:
        round_row = db.get(AviatorRedisRound, round_id)
        round_row.state = "CRASHED"
        newer = AviatorRedisRound(round_id=round_id + 1, server_seed_hash="b" * 64,
            client_seed="recovery-test", nonce=round_id + 1, crash_point=Decimal("2.00"),
            state="BETTING", betting_ends_at_ms=0)
        db.add(newer)
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        bet = AviatorBet(user_id=user_id, round_id=round_id, panel=1,
            amount=Decimal("100.00"), payout=Decimal("0.00"), auto_bet=False,
            status="queued", wallet_mode="main", created_at=datetime.utcnow())
        db.add(bet)
        db.flush()
        WalletLedgerService.debit(db, wallet.id, "cash_balance", bet.amount,
            WalletEntryType.AVIATOR_BET_DEBIT.value, f"recovery-test-debit-{bet.id}",
            "AVIATOR_BET", str(bet.id))
        bet_id = bet.id
    return bet_id


def _engine_epoch(factory):
    with factory() as db:
        return int(db.get(AviatorEngineEpoch, 1).epoch)


def test_stuck_queued_bet_recovery_refunds_once_with_reason(recovery_player, monkeypatch, caplog):
    from conftest import test_engine
    from sqlalchemy.orm import sessionmaker

    factory, user_id, round_id = recovery_player
    monkeypatch.setattr(aviator_persistence, "SessionLocal", factory)
    bet_id = _stuck_queued_bet(factory, user_id, round_id)

    with ThreadPoolExecutor(max_workers=2) as pool:
        epoch = _engine_epoch(factory)
        results = list(pool.map(lambda _: aviator_persistence.recover_stuck_bets(epoch), range(2)))
    assert sum(result["refunded"] for result in results) == 1
    with factory() as db:
        bet = db.get(AviatorBet, bet_id)
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        refunds = db.execute(select(WalletLedger).where(WalletLedger.reference_type == "AVIATOR_BET",
            WalletLedger.reference_id == str(bet_id),
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_REFUND.value)).scalars().all()
        debit = db.execute(select(WalletLedger).where(WalletLedger.reference_type == "AVIATOR_BET",
            WalletLedger.reference_id == str(bet_id),
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_DEBIT.value)).scalars().one()
        action = db.execute(select(AviatorAction).where(
            AviatorAction.idempotency_key == f"aviator-recovery:{bet_id}")).scalars().one()
        assert bet.status == "cancelled"
        assert wallet.cash_balance == Decimal("10000.00")
        assert len(refunds) == 1 and refunds[0].amount == -debit.amount
        assert action.result["reason"] == "queued_bet_removed"
        assert action.result["outcome"] == "refunded"
    assert f"bet_id={bet_id}" in caplog.text
    assert "reason=queued_bet_removed" in caplog.text


def test_finished_active_bet_recovery_marks_lost_without_credit(recovery_player, monkeypatch):
    from conftest import test_engine
    from sqlalchemy.orm import sessionmaker

    factory, user_id, round_id = recovery_player
    monkeypatch.setattr(aviator_persistence, "SessionLocal", factory)
    with factory.begin() as db:
        round_row = db.get(AviatorRedisRound, round_id)
        round_row.state = "CRASHED"
        round_row.started_at_ms = int(datetime.utcnow().timestamp() * 1000) - 10_000
        bet = AviatorBet(user_id=user_id, round_id=round_id, panel=1,
            amount=Decimal("100.00"), payout=Decimal("0.00"), auto_bet=False,
            status="active", wallet_mode="main", created_at=datetime.utcnow())
        db.add(bet)
        db.flush()
        bet_id = bet.id
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        WalletLedgerService.debit(db, wallet.id, "cash_balance", bet.amount,
            WalletEntryType.AVIATOR_BET_DEBIT.value, f"active-recovery-debit-{bet.id}",
            "AVIATOR_BET", str(bet.id))
    assert aviator_persistence.recover_stuck_bets(_engine_epoch(factory))["lost"] == 1
    with factory() as db:
        bet = db.get(AviatorBet, bet_id)
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        assert bet.status == "lost"
        assert wallet.cash_balance == Decimal("9900.00")
        assert db.execute(select(WalletLedger.id).where(
            WalletLedger.reference_type == "AVIATOR_BET",
            WalletLedger.reference_id == str(bet_id),
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_PAYOUT.value)).first() is None


def test_active_bet_on_round_cancelled_before_takeoff_is_refunded_once(recovery_player, monkeypatch):
    factory, user_id, round_id = recovery_player
    monkeypatch.setattr(aviator_persistence, "SessionLocal", factory)
    with factory.begin() as db:
        db.get(AviatorRedisRound, round_id).state = "CRASHED"
        bet = AviatorBet(user_id=user_id, round_id=round_id, panel=1,
            amount=Decimal("100.00"), payout=Decimal("0.00"), auto_bet=False,
            status="active", wallet_mode="main", created_at=datetime.utcnow())
        db.add(bet)
        db.flush()
        bet_id = bet.id
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        WalletLedgerService.debit(db, wallet.id, "cash_balance", bet.amount,
            WalletEntryType.AVIATOR_BET_DEBIT.value, f"void-recovery-debit-{bet.id}",
            "AVIATOR_BET", str(bet.id))
    epoch = _engine_epoch(factory)
    assert aviator_persistence.recover_stuck_bets(epoch)["refunded"] == 1
    assert aviator_persistence.recover_stuck_bets(epoch)["refunded"] == 0
    with factory() as db:
        bet = db.get(AviatorBet, bet_id)
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        refund_rows = db.execute(select(WalletLedger).where(
            WalletLedger.reference_type == "AVIATOR_BET",
            WalletLedger.reference_id == str(bet_id),
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_REFUND.value)).scalars().all()
        assert bet.status == "cancelled"
        assert wallet.cash_balance == Decimal("10000.00")
        assert len(refund_rows) == 1
