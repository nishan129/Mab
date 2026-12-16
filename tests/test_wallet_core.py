import os
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.models.wallet import Wallet, WalletLedger, WalletEntryType
from app.models.aviator import AviatorBet
from app.models.user import User
from app.services.wallet_ledger_service import WalletLedgerService as W, assert_lock_order

pytestmark = pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL required")


@pytest.fixture
def player():
    from conftest import test_engine
    url = make_url(os.environ["TEST_DATABASE_URL"])
    if url.host not in {"localhost", "127.0.0.1", "::1"} or "test" not in (url.database or "").lower():
        pytest.fail("Refusing non-local/test database")
    with Session(test_engine) as s:
        user = User(mobile="wc"+uuid.uuid4().hex[:16], nickname="Wallet Core Test", role="PLAYER",
            status="ACTIVE", age_verified=True)
        s.add(user)
        s.flush()
        wallet = Wallet(user_id=user.id, cash_balance=Decimal("0.00"))
        s.add(wallet)
        s.flush()
        W.credit(s,wallet.id,"cash_balance","100.00",WalletEntryType.OPENING_BALANCE,"fixture-opening-"+uuid.uuid4().hex)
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
        assert replay == first
        assert len([r for r in s.execute(select(WalletLedger).where(WalletLedger.idempotency_key == key)).scalars()]) == 1


def test_failed_funds_and_precision_rejected(player):
    from conftest import test_engine
    with Session(test_engine) as s:
        with pytest.raises(Exception): W.debit(s, player, "cash_balance", "1000", WalletEntryType.BET_DEBIT, uuid.uuid4().hex)
        with pytest.raises(Exception): W.credit(s, player, "cash_balance", "1.001", WalletEntryType.DEPOSIT, uuid.uuid4().hex)
        with pytest.raises(Exception): W.credit(s, player, "cash_balance", "0", WalletEntryType.DEPOSIT, uuid.uuid4().hex)
        with pytest.raises(Exception): W.credit(s, player, "cash_balance", "-1", WalletEntryType.DEPOSIT, uuid.uuid4().hex)
        assert s.get(Wallet, player).cash_balance == Decimal("100.00")
        assert len(s.execute(select(WalletLedger).where(WalletLedger.wallet_id == player)).scalars().all()) == 1


def test_hold_release_and_settle_once(player):
    from conftest import test_engine
    with Session(test_engine) as s:
        key="core-hold-"+uuid.uuid4().hex
        h=W.hold(s, player, "10.00", key)
        s.commit()
        rel=W.release(s, h["hold_id"], key+"-release")
        s.commit()
        again=W.release(s, h["hold_id"], key+"-release")
        assert rel == again and rel["status"] == "RELEASED"


def test_hold_uses_game_bucket_not_withdrawal_bucket(player):
    from conftest import test_engine
    with Session(test_engine) as s:
        wallet=s.get(Wallet, player)
        key="core-hold-bucket-"+uuid.uuid4().hex
        h=W.hold(s, player, "10.00", key)
        assert wallet.frozen_game == Decimal("10.00")
        assert wallet.frozen_withdrawal == Decimal("0.00")
        assert wallet.total_balance == 90.0
        W.release(s,h["hold_id"],key+"-release")
        s.commit()


def test_cashier_balance_view_excludes_game_hold_from_withdrawable_and_withdrawal_frozen(player):
    from conftest import test_engine
    from app.api.v1.cashier import wallet_balance
    with Session(test_engine) as s:
        wallet = s.get(Wallet, player)
        user = s.get(User, wallet.user_id)
        hold = W.hold(s, player, "10.00", "cashier-view-" + uuid.uuid4().hex)
        s.flush()

        response = wallet_balance(current_user=user, db=s)

        assert response["data"]["cash"] == 90.0
        assert response["data"]["available"] == 90.0
        assert response["data"]["frozen"] == 0.0
        assert wallet.frozen_game == Decimal("10.00")
        W.release(s, hold["hold_id"], "cashier-view-release-" + uuid.uuid4().hex)
        s.commit()


@pytest.mark.parametrize("winning", [False, True])
def test_hold_settlement_ledger_and_balance(player, winning):
    from conftest import test_engine
    with Session(test_engine) as s:
        key="settle-"+uuid.uuid4().hex
        hold=W.hold(s,player,"10.00",key,reference_type="GAME_BET",reference_id="b-1")
        s.flush()
        result=W.settle(s,hold["hold_id"],key+"-settle",as_payout=winning,
            payout_amount="25.00" if winning else None)
        s.commit()
        rows=s.execute(select(WalletLedger).where(WalletLedger.reference_id=="b-1").order_by(WalletLedger.id)).scalars().all()
        assert [(r.field,Decimal(r.amount)) for r in rows] == [
            ("cash_balance",Decimal("-10.00")),("frozen_game",Decimal("10.00")),
            ("frozen_game",Decimal("-10.00"))] + ([ ("cash_balance",Decimal("25.00")) ] if winning else [])
        wallet=s.get(Wallet,player)
        assert wallet.cash_balance == (Decimal("115.00") if winning else Decimal("90.00"))
        assert wallet.frozen_game == Decimal("0.00") and wallet.frozen_withdrawal == Decimal("0.00")
        assert W.reconcile(s,player)[0]["mismatches"] == {}


def test_hold_terminal_transitions_and_wrong_amount(player):
    from conftest import test_engine
    with Session(test_engine) as s:
        a=W.hold(s,player,"10",uuid.uuid4().hex)
        with pytest.raises(Exception): W.settle(s,a["hold_id"],uuid.uuid4().hex,settle_amount="9")
        W.settle(s,a["hold_id"],"loss-key")
        s.commit()
        assert W.settle(s,a["hold_id"],"loss-key")=={"hold_id":a["hold_id"],"status":"SETTLED"}
        with pytest.raises(Exception): W.release(s,a["hold_id"],uuid.uuid4().hex)
        b=W.hold(s,player,"5",uuid.uuid4().hex)
        W.release(s,b["hold_id"],"release-key")
        s.commit()
        assert W.release(s,b["hold_id"],"release-key")=={"hold_id":b["hold_id"],"status":"RELEASED"}
        with pytest.raises(Exception): W.settle(s,b["hold_id"],uuid.uuid4().hex)
        assert W.reconcile(s,player)[0]["mismatches"] == {}


def test_idempotency_payload_conflict_and_new_key_retry(player):
    from conftest import test_engine
    with Session(test_engine) as s:
        key="idempotent-"+uuid.uuid4().hex
        first=W.credit(s,player,"cash_balance","3.00",WalletEntryType.DEPOSIT,key)
        s.commit()
        replay=W.credit(s,player,"cash_balance","3.00",WalletEntryType.DEPOSIT,key)
        assert replay==first
        with pytest.raises(Exception): W.credit(s,player,"cash_balance","4.00",WalletEntryType.DEPOSIT,key)
        with pytest.raises(Exception): W.debit(s,player,"cash_balance","1000",WalletEntryType.BET_DEBIT,uuid.uuid4().hex)
        new=W.debit(s,player,"cash_balance","1.00",WalletEntryType.BET_DEBIT,uuid.uuid4().hex)
        assert new["amount"]==Decimal("-1.00")
        s.commit()
        assert W.reconcile(s,player)[0]["mismatches"] == {}


def test_idempotency_unique_constraint_is_enforced(player):
    from conftest import test_engine
    from sqlalchemy.exc import IntegrityError
    with Session(test_engine) as s:
        key = "unique-ledger-" + uuid.uuid4().hex
        first = W.credit(s, player, "cash_balance", "1.00", WalletEntryType.DEPOSIT, key)
        s.commit()
        duplicate = WalletLedger(user_id=first["user_id"], wallet_id=player,
            transaction_id="different-transaction-" + uuid.uuid4().hex,
            field="cash_balance", entry_type=WalletEntryType.DEPOSIT,
            amount=Decimal("1.00"), balance_before=Decimal("100.00"),
            balance_after=Decimal("101.00"), idempotency_key=key)
        s.add(duplicate)
        with pytest.raises(IntegrityError):
            s.flush()
        s.rollback()


def test_twenty_concurrent_duplicate_debits_are_one_movement(player):
    from conftest import test_engine
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy.orm import sessionmaker
    factory=sessionmaker(bind=test_engine,expire_on_commit=False)
    key="parallel-same-"+uuid.uuid4().hex
    def run(_):
        with factory.begin() as s:
            return W.debit(s,player,"cash_balance","1.00",WalletEntryType.BET_DEBIT,key)
    with ThreadPoolExecutor(max_workers=20) as pool:
        results=list(pool.map(run,range(20)))
    assert all(result==results[0] for result in results)
    with factory() as s:
        rows=s.execute(select(WalletLedger).where(WalletLedger.wallet_id==player,
            WalletLedger.idempotency_key==key)).scalars().all()
        assert len(rows)==1 and s.get(Wallet,player).cash_balance==Decimal("99.00")
        assert W.reconcile(s,player)[0]["mismatches"]=={}


def test_parallel_debits_never_overdraw(player):
    from conftest import test_engine
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy.orm import sessionmaker
    factory=sessionmaker(bind=test_engine,expire_on_commit=False)
    with factory.begin() as s: W.debit(s,player,"cash_balance","90.00",WalletEntryType.BET_DEBIT,"set-low-"+uuid.uuid4().hex)
    def run(i):
        try:
            with factory.begin() as s:
                W.debit(s,player,"cash_balance","3.00",WalletEntryType.BET_DEBIT,f"parallel-{i}-{uuid.uuid4().hex}")
            return True
        except Exception: return False
    with ThreadPoolExecutor(max_workers=10) as pool: outcomes=list(pool.map(run,range(10)))
    assert sum(outcomes)==3
    with factory() as s:
        assert s.get(Wallet,player).cash_balance==Decimal("1.00")
        assert W.reconcile(s,player)[0]["mismatches"]=={}


def test_opposite_wallet_transfers_lock_in_user_order(player):
    from conftest import test_engine
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy import event
    factory=sessionmaker(bind=test_engine,expire_on_commit=False)
    with factory.begin() as s:
        user=User(mobile="wc"+uuid.uuid4().hex[:16],nickname="Wallet Core Other",role="PLAYER",status="ACTIVE")
        s.add(user); s.flush(); other=Wallet(user_id=user.id,cash_balance=Decimal("0.00")); s.add(other); s.flush(); other_id=other.id
        W.credit(s,other_id,"cash_balance","100.00",WalletEntryType.OPENING_BALANCE,"other-opening-"+uuid.uuid4().hex)
    lock_queries=[]
    def capture(conn, cursor, statement, parameters, context, executemany):
        lowered=statement.lower()
        if "from wallets" in lowered and "for update" in lowered:
            lock_queries.append(lowered)
    event.listen(test_engine,"before_cursor_execute",capture)
    def run(a,b,i):
        with factory.begin() as s:
            return W.transfer(s,a,b,"cash_balance","1.00",f"transfer-{i}-{uuid.uuid4().hex}","EXCHANGE_MATCH","m1")
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda x:run(*x),[(player,other_id,1),(other_id,player,2)]))
    finally:
        event.remove(test_engine,"before_cursor_execute",capture)
    transfer_locks=[sql for sql in lock_queries if "where wallets.id in" in sql]
    assert transfer_locks and all("order by wallets.user_id asc" in sql for sql in transfer_locks)
    with factory() as s:
        assert W.reconcile(s,player)[0]["mismatches"]=={}
        assert W.reconcile(s,other_id)[0]["mismatches"]=={}


def test_concurrent_release_and_settle_have_one_terminal_winner(player):
    from conftest import test_engine
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy.orm import sessionmaker
    factory=sessionmaker(bind=test_engine,expire_on_commit=False)
    with factory.begin() as s:
        hold=W.hold(s,player,"10.00","race-hold-"+uuid.uuid4().hex)
        hold_id=hold["hold_id"]
    def release():
        try:
            with factory.begin() as s: return W.release(s,hold_id,"race-release")
        except Exception: return None
    def settle():
        try:
            with factory.begin() as s: return W.settle(s,hold_id,"race-settle")
        except Exception: return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=[pool.submit(release),pool.submit(settle)]
        values=[f.result() for f in results]
    assert sum(value is not None for value in values)==1
    with factory() as s:
        assert s.get(Wallet,player).frozen_game==Decimal("0.00")
        assert W.reconcile(s,player)[0]["mismatches"]=={}


def test_lock_order_guard():
    class Dummy: info={}
    d=Dummy()
    assert_lock_order(d, "wallet")
    with pytest.raises(AssertionError): assert_lock_order(d, "bet")


def test_outer_transaction_rolls_back_wallet_and_ledger(player):
    from conftest import test_engine
    with Session(test_engine) as s:
        try:
            with s.begin():
                before=s.get(Wallet,player).cash_balance
                W.credit(s,player,"cash_balance","7.00",WalletEntryType.DEPOSIT,"rollback-"+uuid.uuid4().hex)
                s.flush()
                raise RuntimeError("simulated failure after wallet movement")
        except RuntimeError:
            pass
        assert s.get(Wallet,player).cash_balance==before
        assert W.reconcile(s,player)[0]["mismatches"]=={}


def test_caller_transaction_commits_or_rolls_back_dummy_bet_and_wallet(player):
    from conftest import test_engine
    with Session(test_engine) as s:
        user_id=s.get(Wallet,player).user_id
        s.rollback()
        bet_id=None
        try:
            with s.begin():
                bet=AviatorBet(user_id=user_id,round_id=200001,panel=1,amount=Decimal("5.00"),
                    payout=Decimal("0.00"),auto_bet=False,status="pending",wallet_mode="main")
                s.add(bet)
                W.debit(s,player,"cash_balance","5.00",WalletEntryType.AVIATOR_BET_DEBIT,"joined-tx-"+uuid.uuid4().hex)
                s.flush()
                bet_id=bet.id
                raise RuntimeError("caller transaction rollback")
        except RuntimeError:
            pass
        assert bet_id is not None and s.get(AviatorBet,bet_id) is None
        assert s.get(Wallet,player).cash_balance==Decimal("100.00")
        assert W.reconcile(s,player)[0]["mismatches"]=={}
