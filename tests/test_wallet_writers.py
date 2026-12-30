"""W1 regression coverage against the disposable Postgres database."""
import ast
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.api.v1 import cashier, mail
from app.core.exceptions import BadRequestException
from app.core.security import create_access_token
from app.models.activity import GiftCode
from app.models.aviator import AviatorBet
from app.models.inventory import MailMessage, UserBagItem
from app.models.promotion import AffiliateCommission
from app.models.user import User
from app.models.vip import UserVipProgress
from app.models.wallet import Wallet, WalletLedger, WalletTransaction
from app.schemas.mail_bag import ClaimMailRewardRequest
from app.schemas.user import ClaimItemRequest
from app.services import aviator_games
from app.services.activity_service import ActivityService
from app.services.admin_service import AdminService
from app.services.promotion_service import PromotionService
from app.services.vip_service import VipService
from app.services.wallet_ledger_service import BALANCE_FIELDS, WalletLedgerService
from app.services.wallet_service import WalletService


@pytest.fixture
def player(db_session):
    user = User(mobile="919" + str(uuid4().int)[:9], role="PLAYER", status="ACTIVE")
    db_session.add(user)
    db_session.flush()
    wallet = Wallet(user_id=user.id, cash_balance=Decimal("50"))
    db_session.add(wallet)
    db_session.commit()
    return user, wallet


def movements(db, wallet):
    rows = db.query(WalletLedger).filter_by(wallet_id=wallet.id).order_by(WalletLedger.id).all()
    for row in rows:
        assert row.idempotency_key and row.reference_id and row.reference_type
        assert row.balance_before + row.amount == row.balance_after
    return [(r.entry_type, r.field, r.amount) for r in rows]


def test_admin_opening_and_signed_adjustments(db_session, player):
    user, wallet = player
    admin = db_session.query(User).filter_by(role="ADMIN").one()
    assert movements(db_session, admin.wallet) == [("OPENING_BALANCE", "cash_balance", 100000)]
    for delta in (100, -25):
        key = uuid4().hex
        args = (db_session, admin.id, user.id, Decimal(delta), "W1 adjustment", key)
        AdminService.adjust_wallet(*args)
        assert AdminService.adjust_wallet(*args)["duplicate"]
    assert wallet.cash_balance == 125
    assert db_session.query(WalletTransaction).filter_by(user_id=user.id).count() == 2
    assert movements(db_session, wallet) == [
        ("ADMIN_ADJUST", "cash_balance", 100), ("ADMIN_ADJUST", "cash_balance", -25)]


@pytest.mark.parametrize("reward", ["mail", "bag", "attendance", "gift", "commission"])
def test_claim_and_retry_post_once(db_session, player, reward):
    user, wallet = player
    expected = ("BONUS_CREDIT", "bonus_balance", 10)
    if reward == "mail":
        msg = MailMessage(user_id=user.id, title="Test", content="Reward", reward_amount=10)
        db_session.add(msg)
        db_session.flush()
        def claim():
            mail.claim_mail_reward(ClaimMailRewardRequest(mailId=msg.id), user, db_session)
    elif reward == "bag":
        item = UserBagItem(user_id=user.id, item_unique_id=uuid4().hex,
                           item_id=101, item_name="Test", value=10)
        db_session.add(item)
        def claim():
            mail.claim_bag_item(ClaimItemRequest(itemId=101, itemUniqueId=item.item_unique_id), user, db_session)
    elif reward == "attendance":
        def claim():
            ActivityService.check_in(db_session, user.id)
    elif reward == "gift":
        gift = GiftCode(code="W1GIFT", reward_amount=10, max_uses=3)
        db_session.add(gift)
        def claim():
            ActivityService.redeem_code(db_session, user.id, gift.code)
    else:
        db_session.add_all([AffiliateCommission(user_id=user.id, from_user_id=user.id,
            turnover_amount=1000, commission_amount=Decimal(amount)) for amount in ("6.11", "3.89")])
        expected = ("PROMOTION_CREDIT", "cash_balance", 10)
        def claim():
            PromotionService.claim_commission(db_session, user.id)
    db_session.commit()
    claim()
    with pytest.raises(BadRequestException):
        claim()
    assert movements(db_session, wallet) == [expected]
    assert wallet.cash_balance + wallet.bonus_balance == 60


@pytest.mark.parametrize(("kind", "value"), [("DAILY", 15.5), ("MONTHLY", 50), ("UPGRADE", 100)])
def test_vip_claim_once_per_period_or_level(db_session, player, kind, value):
    user, wallet = player
    progress = UserVipProgress(user_id=user.id, current_level=1)
    db_session.add(progress)
    db_session.commit()
    for _ in range(2):
        VipService.claim_reward(db_session, user.id, kind)
    assert movements(db_session, wallet) == [("BONUS_CREDIT", "bonus_balance", value)]
    assert wallet.bonus_balance == value
    if kind != "UPGRADE":
        assert getattr(progress, f"{kind.lower()}_cashback_claimed") == value


@pytest.mark.parametrize(("path", "entry", "field"), [
    ("/api/v1/activity/spin-wheel", "BONUS_CREDIT", "cash_balance"),
    ("/api/og/game/dream11/free-pass/spin", "FANTASY_PRIZE", "bonus_balance"),
])
def test_spin_retries_replay_original_draw(db_session, player, client, monkeypatch, path, entry, field):
    user, wallet = player
    headers = {"Token": create_access_token(user.id), "Idempotency-Key": uuid4().hex}
    monkeypatch.setattr("app.config.settings.SPIN_WHEEL_ENABLED", True)
    monkeypatch.setattr("app.config.settings.FANTASY_FREE_PASS_ENABLED", True)
    monkeypatch.setattr("secrets.randbelow", lambda upper: 90)
    monkeypatch.setattr("secrets.choice", lambda prizes: prizes[1])
    first = client.post(path, headers=headers)
    assert first.json()["status"] == 200
    monkeypatch.setattr("secrets.randbelow", lambda upper: 150)
    monkeypatch.setattr("secrets.choice", lambda prizes: prizes[2])
    assert client.post(path, headers=headers).json() == first.json()
    db_session.refresh(wallet)
    assert movements(db_session, wallet) == [(entry, field, 10)]


def test_vault_both_directions_and_claim_all(db_session, player, client):
    user, wallet = player
    for path in ("pay/vault/transfer-in?amount=30", "pay/vault/transfer-out?amount=10", "account/get/gullak"):
        headers = {"Token": create_access_token(user.id), "Idempotency-Key": uuid4().hex}
        response = client.post("/api/" + path, headers=headers).json()
        assert response["status"] == 200
        assert client.post("/api/" + path, headers=headers).json() == response
    db_session.refresh(wallet)
    assert (wallet.cash_balance, wallet.gullak_balance) == (50, 0)
    assert movements(db_session, wallet) == [
        ("GULLAK_DEPOSIT", "cash_balance", -30), ("GULLAK_DEPOSIT", "gullak_balance", 30),
        ("GULLAK_RELEASE", "gullak_balance", -10), ("GULLAK_RELEASE", "cash_balance", 10),
        ("GULLAK_RELEASE", "gullak_balance", -20), ("GULLAK_RELEASE", "cash_balance", 20)]


def test_concurrent_vault_retries_commit_only_one_transfer(db_session, player):
    user, wallet = player
    user_id, wallet_id, key = user.id, wallet.id, uuid4().hex
    engine, ready = db_session.get_bind(), Barrier(2)

    def deposit():
        with Session(engine) as session:
            loaded = session.get(Wallet, wallet_id)
            assert loaded.cash_balance == 50
            ready.wait(timeout=5)
            return WalletService.transfer_to_vault(session, user_id, Decimal("30"), key)

    with ThreadPoolExecutor(max_workers=2) as workers:
        results = [workers.submit(deposit) for _ in range(2)]
        assert results[0].result() == results[1].result()
    db_session.refresh(wallet)
    assert (wallet.cash_balance, wallet.gullak_balance) == (20, 30)
    assert movements(db_session, wallet) == [
        ("GULLAK_DEPOSIT", "cash_balance", -30), ("GULLAK_DEPOSIT", "gullak_balance", 30)]


def test_vault_second_leg_failure_rolls_back_debit_and_retry_key(db_session, player):
    user, wallet = player
    key = uuid4().hex
    def fail_second_leg(session, flush_context, instances):
        if any(isinstance(row, WalletLedger) and row.field == "gullak_balance" for row in session.new):
            raise RuntimeError("second leg failed")

    event.listen(db_session, "before_flush", fail_second_leg)
    try:
        with pytest.raises(RuntimeError, match="second leg failed"):
            WalletService.transfer_to_vault(db_session, user.id, Decimal("30"), key)
    finally:
        event.remove(db_session, "before_flush", fail_second_leg)
    db_session.refresh(wallet)
    assert (wallet.cash_balance, wallet.gullak_balance) == (50, 0)
    assert movements(db_session, wallet) == []
    WalletService.transfer_to_vault(db_session, user.id, Decimal("30"), key)
    assert (wallet.cash_balance, wallet.gullak_balance) == (20, 30)
    assert len(movements(db_session, wallet)) == 2


@pytest.mark.parametrize("entry", ["BET_REFUND", "BET_PAYOUT"])
def test_aviator_compatibility_credit_once(db_session, player, entry):
    user, wallet = player
    bet = AviatorBet(user_id=user.id, round_id=1, panel=1, amount=10, status="active")
    db_session.add(bet)
    db_session.flush()
    for _ in range(2):
        aviator_games._post_wallet(db_session, wallet, Decimal("10"), entry, bet)
    assert wallet.cash_balance == 60
    assert movements(db_session, wallet) == [(entry, "cash_balance", 10)]
    db_session.rollback()
    assert wallet.cash_balance == 50 and movements(db_session, wallet) == []


def test_cashier_and_aviator_versions_follow_wallet_without_cash_ledger(db_session, player):
    user, wallet = player
    before = cashier.wallet_balance(user, db_session)["data"]
    # Simulate historical data repaired elsewhere without any new cash-ledger row.
    wallet.cash_balance = 150
    wallet.updated_at += timedelta(microseconds=1)
    db_session.commit()
    after = cashier.wallet_balance(user, db_session)["data"]
    assert (before["cash"], after["cash"]) == (50, 150)
    assert before["version"] < after["version"] < 2**53
    assert aviator_games._main_wallet_snapshot(db_session, wallet)["version"] == after["version"]


def test_report_finds_unposted_opening_and_unledgered_bucket_without_repair(db_session, player):
    _, wallet = player
    WalletLedgerService.credit(db_session, wallet.id, "cash_balance", 100, "DEPOSIT",
                               "report:credit", "TEST", str(wallet.id))
    db_session.commit()
    def run_report():
        return subprocess.run([sys.executable, "-m", "scripts.reconcile_wallets"],
                              capture_output=True, text=True, timeout=10, check=True).stdout
    assert "cash_balance" in run_report(), "The initial unposted 50 must remain visible"
    wallet.bonus_balance = 7
    db_session.commit()
    report = [json.loads(line) for line in run_report().splitlines()]
    gaps = {row["field"]: row for row in report[:-1] if row["wallet_id"] == wallet.id}
    assert set(gaps) == {"cash_balance", "bonus_balance"}
    assert Decimal(gaps["cash_balance"]["difference"]) == 50
    assert gaps["cash_balance"]["breaks"] == 1
    assert Decimal(gaps["bonus_balance"]["difference"]) == 7
    assert report[-1]["wallets_affected"] == 1
    db_session.refresh(wallet)
    assert (wallet.cash_balance, wallet.bonus_balance) == (150, 7)
    assert movements(db_session, wallet) == [("DEPOSIT", "cash_balance", 100)]


def test_balance_writes_are_confined_to_ledger_service():
    root = Path(__file__).resolve().parents[1]
    bypasses = []
    for path in [*root.joinpath("app").rglob("*.py"), root / "verify_bdg_features.py",
                 root / "scripts/benchmark_aviator_actions.py"]:
        if path == root / "app/services/wallet_ledger_service.py":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
            if (isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store)
                    and node.attr in BALANCE_FIELDS):
                bypasses.append((str(path.relative_to(root)), node.lineno))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id == "WalletLedger" or (node.func.id == "Wallet" and any(
                        kw.arg in BALANCE_FIELDS and not (isinstance(kw.value, ast.Constant) and kw.value.value == 0)
                        for kw in node.keywords)):
                    bypasses.append((str(path.relative_to(root)), node.lineno))
    assert not bypasses
