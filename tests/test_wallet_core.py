import os
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.models.wallet import Wallet, WalletLedger, WalletEntryType
from app.services.wallet_ledger_service import WalletLedgerService as W, assert_lock_order

pytestmark = pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL required")


@pytest.fixture
def player():
    from conftest import test_engine
    url = make_url(os.environ["TEST_DATABASE_URL"])
    if url.host not in {"localhost", "127.0.0.1", "::1"} or "test" not in (url.database or "").lower():
        pytest.fail("Refusing non-local/test database")
    with Session(test_engine) as s:
        user_id = s.execute(select(Wallet.user_id).limit(1)).scalar_one_or_none()
        if user_id is None:
            pytest.skip("No seeded test user wallet")
        wallet = s.execute(select(Wallet).where(Wallet.user_id == user_id)).scalar_one()
        wallet.cash_balance = Decimal("100.00")
        wallet.frozen_withdrawal = Decimal("0.00")
        s.commit()
        yield wallet.id


def test_debit_credit_and_replay(player):
    from conftest import test_engine
    with Session(test_engine) as s:
        W.debit(s, player, "cash_balance", "20.00", WalletEntryType.BET_DEBIT, "core-debit-"+uuid.uuid4().hex)
        s.commit()
        key = "core-credit-" + uuid.uuid4().hex
        first = W.credit(s, player, "cash_balance", "5.00", WalletEntryType.DEPOSIT, key)
        s.commit()
        replay = W.credit(s, player, "cash_balance", "5.00", WalletEntryType.DEPOSIT, key)
        assert replay["replayed"] and replay["ledger_id"] == first["ledger_id"]
        assert len([r for r in s.execute(select(WalletLedger).where(WalletLedger.idempotency_key == key)).scalars()]) == 1


def test_failed_funds_and_precision_rejected(player):
    from conftest import test_engine
    with Session(test_engine) as s:
        with pytest.raises(Exception): W.debit(s, player, "cash_balance", "1000", WalletEntryType.BET_DEBIT, uuid.uuid4().hex)
        with pytest.raises(Exception): W.credit(s, player, "cash_balance", "1.001", WalletEntryType.DEPOSIT, uuid.uuid4().hex)


def test_hold_release_and_settle_once(player):
    from conftest import test_engine
    with Session(test_engine) as s:
        key="core-hold-"+uuid.uuid4().hex
        h=W.hold(s, player, "10.00", key)
        s.commit()
        rel=W.release(s, h["hold_id"], key+"-release")
        s.commit()
        again=W.release(s, h["hold_id"], key+"-release")
        assert rel["status"] == again["status"] == "RELEASED" and again["replayed"]


def test_lock_order_guard():
    class Dummy: info={}
    d=Dummy()
    assert_lock_order(d, "wallet")
    with pytest.raises(AssertionError): assert_lock_order(d, "bet")
