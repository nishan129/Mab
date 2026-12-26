from datetime import datetime, timedelta
from decimal import Decimal
import uuid

from sqlalchemy import select
import pytest

from app.core.security import create_access_token
from app.api.v1 import cashier
from app.database import get_db
from app.models.payment import PaymentMethod, PaymentOrder, PayoutMethod, WithdrawalOrder
from app.models.user import User
from app.models.wallet import Wallet
from app.services.admin_service import AdminService
from app.services.wallet_service import WalletService
from app.schemas.wallet import AddUtrRequest
from app.core.exceptions import BadRequestException


def _player_with_method(db_session):
    suffix = uuid.uuid4().hex[:10]
    player = User(mobile=f"919{suffix[:9]}", nickname="Deposit visibility test", status="ACTIVE", role="PLAYER")
    db_session.add(player)
    db_session.flush()
    db_session.add(Wallet(user_id=player.id))
    method = PaymentMethod(
        code=f"TEST_UPI_{suffix.upper()}", name="Test UPI", type="UPI",
        min_amount=Decimal("100.00"), max_amount=Decimal("50000.00"), is_active=True,
    )
    db_session.add(method)
    db_session.flush()
    return player, method


def _order(user_id, amount, created_at, utr=None):
    return PaymentOrder(
        order_id=f"ORDTEST{uuid.uuid4().hex[:20].upper()}", user_id=user_id,
        amount=Decimal(amount), currency="INR", pay_channel="TEST_UPI",
        status="PENDING", utr_number=utr, created_at=created_at,
        expire_time=created_at + timedelta(minutes=15),
    )


def test_deposit_counts_sort_order_and_24_hour_expiry(client, db_session):
    player, _ = _player_with_method(db_session)
    baseline = AdminService.get_system_stats(db_session)
    now = datetime.utcnow()
    recent_no_utr = _order(player.id, "100.00", now - timedelta(hours=2))
    recent_with_utr = _order(player.id, "200.00", now - timedelta(hours=3), "RECENTUTR123")
    old_no_utr = _order(player.id, "300.00", now - timedelta(hours=25))
    old_with_utr = _order(player.id, "400.00", now - timedelta(hours=26), "OLDUTR123456")
    db_session.add_all([recent_no_utr, recent_with_utr, old_no_utr, old_with_utr])
    db_session.commit()

    rows = AdminService.list_deposits(db_session, status="ALL")["deposits"]
    row_positions = {row["orderId"]: index for index, row in enumerate(rows)}
    assert row_positions[recent_with_utr.order_id] < row_positions[recent_no_utr.order_id]
    assert db_session.get(PaymentOrder, old_no_utr.order_id).status == "EXPIRED"
    assert db_session.get(PaymentOrder, old_with_utr.order_id).status == "PENDING"

    stats = AdminService.get_system_stats(db_session)
    assert stats.pendingDepositsWithUtrCount == baseline.pendingDepositsWithUtrCount + 2
    assert stats.pendingDepositsWithoutUtrCount == baseline.pendingDepositsWithoutUtrCount + 1

    admin = db_session.execute(select(User).where(User.role == "ADMIN")).scalars().first()
    admin_token = create_access_token(admin.id, role="ADMIN", mobile=admin.mobile)
    response = client.get("/api/admin/stats", headers={"Token": admin_token})
    assert response.status_code == 200
    assert response.json()["data"]["pendingDepositsWithUtrCount"] == stats.pendingDepositsWithUtrCount
    assert response.json()["data"]["pendingDepositsWithoutUtrCount"] == stats.pendingDepositsWithoutUtrCount


def test_customer_order_history_expires_only_pending_orders_without_utr(client, db_session):
    player, _ = _player_with_method(db_session)
    now = datetime.utcnow()
    no_utr = _order(player.id, "500.00", now - timedelta(hours=25))
    with_utr = _order(player.id, "600.00", now - timedelta(hours=25), "KEPTUTR123456")
    db_session.add_all([no_utr, with_utr])
    db_session.commit()
    token = create_access_token(player.id, role="PLAYER", mobile=player.mobile)

    response = client.post("/api/account/my/orders", headers={"Token": token}, json={"type": "DEPOSIT"})

    assert response.status_code == 200
    assert db_session.get(PaymentOrder, no_utr.order_id).status == "EXPIRED"
    assert db_session.get(PaymentOrder, with_utr.order_id).status == "PENDING"


def test_customer_order_history_paginates_combined_order_types(client, db_session):
    player, _ = _player_with_method(db_session)
    now = datetime.utcnow()
    payout = PayoutMethod(user_id=player.id, type="UPI", account_holder="Test Player",
        upi_id="test-player@upi")
    db_session.add(payout)
    db_session.flush()
    deposits = [_order(player.id, "100.00", now - timedelta(minutes=idx), f"UTR{idx:09d}")
        for idx in (1, 3)]
    withdrawals = [WithdrawalOrder(order_id=f"WDTEST{idx}", user_id=player.id,
        payout_method_id=payout.id, amount=Decimal("50.00"), status="IN_REVIEW",
        created_at=now - timedelta(minutes=idx)) for idx in (2, 4)]
    db_session.add_all([*deposits, *withdrawals])
    db_session.commit()
    token = create_access_token(player.id, role="PLAYER", mobile=player.mobile)
    headers = {"Token": token}

    page_one = client.post("/api/account/my/orders", headers=headers,
        json={"type": "ALL", "page": 1, "pageSize": 2}).json()["data"]["orders"]
    page_two = client.post("/api/account/my/orders", headers=headers,
        json={"type": "ALL", "page": 2, "pageSize": 2}).json()["data"]["orders"]

    combined = page_one + page_two
    assert len(page_one) == len(page_two) == 2
    assert {order["orderId"] for order in combined} == {
        deposits[0].order_id, deposits[1].order_id,
        withdrawals[0].order_id, withdrawals[1].order_id,
    }
    assert [order["type"] for order in combined] == ["DEPOSIT", "WITHDRAWAL", "DEPOSIT", "WITHDRAWAL"]


def test_customer_order_history_rejects_unbounded_page_size(client, db_session):
    player, _ = _player_with_method(db_session)
    db_session.commit()
    token = create_access_token(player.id, role="PLAYER", mobile=player.mobile)
    response = client.post("/api/account/my/orders", headers={"Token": token},
        json={"page": 1, "pageSize": 1000000})
    assert response.json()["status"] == 400


def test_expired_order_rejects_late_utr_submission(db_session):
    player, _ = _player_with_method(db_session)
    order = _order(player.id, "650.00", datetime.utcnow() - timedelta(hours=25))
    db_session.add(order)
    db_session.commit()

    with pytest.raises(BadRequestException, match="deposit order has expired"):
        WalletService.add_utr(db_session, player.id, AddUtrRequest(orderId=order.order_id, utr="LATEUTR12345"))

    assert db_session.get(PaymentOrder, order.order_id).status == "EXPIRED"


def test_utr_submission_sends_admin_event(client, db_session, monkeypatch):
    player, method = _player_with_method(db_session)
    order = _order(player.id, "700.00", datetime.utcnow())
    order.pay_channel = method.code
    order.payment_method_id = method.id
    db_session.add(order)
    db_session.commit()
    token = create_access_token(player.id, role="PLAYER", mobile=player.mobile)
    events = []

    async def capture(user_id, message):
        events.append((user_id, message))

    monkeypatch.setattr(cashier.ws_manager, "send_personal_json", capture)
    response = client.post(
        "/api/pay/add/utr", headers={"Token": token},
        json={"orderId": order.order_id, "utr": "EVENTUTR12345"},
    )

    assert response.status_code == 200
    assert response.json()["data"]["status"] == "PENDING"
    assert events
    assert all(message["code"] == "ADMIN_UTR_SUBMITTED" for _, message in events)
    assert all(message["data"]["orderId"] == order.order_id for _, message in events)
