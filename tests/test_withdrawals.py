from decimal import Decimal
import uuid

import pytest
from sqlalchemy import select

from conftest import TestSessionLocal
from app.models.user import User
from app.models.wallet import Wallet, WalletLedger
from app.models.payment import PayoutMethod, WithdrawalLedger, WithdrawalOrder
from app.schemas.wallet import AddPayoutMethodRequest, WithdrawalApplyRequest
from app.services.wallet_service import WalletService
from app.services.admin_service import AdminService
from app.services.wallet_ledger_service import WalletLedgerService


@pytest.fixture
def withdrawal_fixture():
    with TestSessionLocal() as session:
        user = User(mobile=f"919{uuid.uuid4().int % 10**9:09d}", nickname="Withdrawal tester", role="PLAYER", status="ACTIVE")
        admin = session.execute(select(User).where(User.role == "ADMIN")).scalars().first()
        session.add(user)
        session.flush()
        wallet = Wallet(user_id=user.id, cash_balance=Decimal("1000.00"), wager_requirement=Decimal("0.00"))
        session.add(wallet)
        method = PayoutMethod(user_id=user.id, type="UPI", account_holder="Test User", upi_id="tester@bank")
        session.add(method)
        session.commit()
        yield session, user, admin, wallet, method


def test_withdrawal_reserve_reject_refund_and_paid_lifecycle(withdrawal_fixture):
    session, user, admin, wallet, method = withdrawal_fixture

    first = WalletService.apply_withdrawal(session, user.id, WithdrawalApplyRequest(amount="200.00", payTypeId=method.id), "withdrawal-test-key-0001")
    assert first["status"] == "IN_REVIEW"
    assert Decimal(wallet.cash_balance) == Decimal("800.00")
    assert Decimal(wallet.frozen_withdrawal) == Decimal("200.00")

    retry = WalletService.apply_withdrawal(session, user.id, WithdrawalApplyRequest(amount="200.00", payTypeId=method.id), "withdrawal-test-key-0001")
    assert retry["orderId"] == first["orderId"]
    assert Decimal(wallet.cash_balance) == Decimal("800.00")

    rejected = AdminService.review_withdrawal(session, admin.id, first["orderId"], "REJECT", "Incorrect UPI ID")
    assert rejected["status"] == "REJECTED"
    assert Decimal(wallet.cash_balance) == Decimal("1000.00")
    assert Decimal(wallet.frozen_withdrawal) == Decimal("0.00")
    assert session.execute(select(WithdrawalLedger).where(WithdrawalLedger.withdrawal_id == first["orderId"])).scalars().all().__len__() == 2
    ledger_entries = session.execute(select(WalletLedger).where(WalletLedger.wallet_id == wallet.id)).scalars().all()
    assert {entry.entry_type for entry in ledger_entries} == {"WITHDRAW_RESERVE", "WITHDRAW_RELEASE"}
    assert WalletLedgerService.reconcile(session, wallet.id)[0]["mismatches"] == {}
    with pytest.raises(Exception):
        AdminService.review_withdrawal(session, admin.id, first["orderId"], "REJECT", "Duplicate refund")
    assert Decimal(wallet.cash_balance) == Decimal("1000.00")

    second = WalletService.apply_withdrawal(session, user.id, WithdrawalApplyRequest(amount="250.00", payTypeId=method.id), "withdrawal-test-key-0002")
    approved = AdminService.review_withdrawal(session, admin.id, second["orderId"], "APPROVE")
    assert approved["status"] == "APPROVED"
    assert Decimal(wallet.cash_balance) == Decimal("750.00")
    assert Decimal(wallet.frozen_withdrawal) == Decimal("250.00")
    processing = AdminService.mark_withdrawal_processing(session, admin.id, second["orderId"])
    assert processing["status"] == "PROCESSING"
    paid = AdminService.mark_withdrawal_paid(session, admin.id, second["orderId"])
    assert paid["status"] == "PAID"
    assert Decimal(wallet.frozen_withdrawal) == Decimal("0.00")
    assert Decimal(wallet.total_withdrawn) == Decimal("250.00")

    third = WalletService.apply_withdrawal(session, user.id, WithdrawalApplyRequest(amount="200.00", payTypeId=method.id), "withdrawal-test-key-0004")
    AdminService.review_withdrawal(session, admin.id, third["orderId"], "APPROVE")
    AdminService.mark_withdrawal_processing(session, admin.id, third["orderId"])
    failed = AdminService.fail_withdrawal(session, admin.id, third["orderId"], "Bank transfer returned")
    assert failed["status"] == "FAILED"
    assert Decimal(wallet.cash_balance) == Decimal("750.00")
    assert Decimal(wallet.frozen_withdrawal) == Decimal("0.00")
    with pytest.raises(Exception):
        AdminService.fail_withdrawal(session, admin.id, third["orderId"], "Duplicate failure")
    assert Decimal(wallet.cash_balance) == Decimal("750.00")


def test_insufficient_balance_does_not_create_or_debit(withdrawal_fixture):
    session, user, _, wallet, method = withdrawal_fixture
    with pytest.raises(Exception):
        WalletService.apply_withdrawal(session, user.id, WithdrawalApplyRequest(amount="1200.00", payTypeId=method.id), "withdrawal-test-key-0003")
    assert Decimal(wallet.cash_balance) == Decimal("1000.00")
    assert Decimal(wallet.frozen_withdrawal) == Decimal("0.00")
    assert session.execute(select(WithdrawalOrder).where(WithdrawalOrder.user_id == user.id)).scalars().all() == []


def test_eligible_main_wallet_balance_can_be_withdrawn_from_bonus_balance(withdrawal_fixture):
    session, user, admin, wallet, method = withdrawal_fixture
    wallet.cash_balance = Decimal("0.00")
    wallet.bonus_balance = Decimal("1777.00")
    wallet.wager_requirement = Decimal("0.00")
    session.commit()

    info = WalletService.get_withdrawal_info(session, user.id)
    assert info.withdrawableBalance == 1777.0
    request = WalletService.apply_withdrawal(session, user.id, WithdrawalApplyRequest(amount="500.00", payTypeId=method.id), "withdrawal-bonus-key-0005")
    assert request["status"] == "IN_REVIEW"
    assert Decimal(wallet.cash_balance) == Decimal("0.00")
    assert Decimal(wallet.bonus_balance) == Decimal("1277.00")
    assert Decimal(wallet.frozen_withdrawal) == Decimal("500.00")

    rejected = AdminService.review_withdrawal(session, admin.id, request["orderId"], "REJECT", "Account verification failed")
    assert rejected["status"] == "REJECTED"
    assert Decimal(wallet.bonus_balance) == Decimal("1777.00")
    assert Decimal(wallet.cash_balance) == Decimal("0.00")


def test_bank_destinations_are_encrypted_and_validated(withdrawal_fixture):
    session, user, _, _, _ = withdrawal_fixture
    request = AddPayoutMethodRequest(type="BANK", accountHolder="Test User", bankName="Example Bank",
        accountNumber="123456789012", confirmAccountNumber="123456789012", ifsc="HDFC0000123")
    method = WalletService.bind_payout_method(session, user.id, request)
    stored = session.execute(select(PayoutMethod).where(PayoutMethod.id == method.id)).scalars().one()
    assert stored.account_number.startswith("enc:v1:")
    assert WalletService.decrypt_account(stored.account_number) == "123456789012"
    with pytest.raises(ValueError):
        AddPayoutMethodRequest(type="BANK", accountHolder="Test User", bankName="Example Bank",
            accountNumber="123456789012", confirmAccountNumber="111111111111", ifsc="BADIFSC")
