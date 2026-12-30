import re
import secrets
import time
from datetime import datetime, timedelta
from uuid import uuid4

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.twofactor.totp import TOTP
from sqlalchemy import select

from app.config import settings
from app.core.security import create_access_token, get_password_hash
from app.main import app
from app.models.auth_state import AdminAuthenticator
from app.models.compliance import AuditLog
from app.models.inventory import MailMessage
from app.models.payment import PaymentOrder, PayoutMethod, WithdrawalOrder
from app.models.user import User, UserCredential
from app.models.wallet import Wallet, WalletLedger
from app.services.admin_mfa import encrypt_seed


def actor(db, role, *, enroll=False):
    person = User(role=role, status="ACTIVE")
    db.add(person)
    db.flush()
    db.add(Wallet(user_id=person.id))
    verification = {}
    if enroll:
        password = secrets.token_urlsafe(24)
        seed = secrets.token_bytes(20)
        key_id, ciphertext = encrypt_seed(seed)
        db.add(AdminAuthenticator(user_id=person.id, key_id=key_id, encrypted_seed=ciphertext))
        db.add(UserCredential(user_id=person.id, identity_type="PHONE_PASSWORD", identifier=uuid4().hex,
                              credential_hash=get_password_hash(password)))
        verification = {"password": password, "code": TOTP(seed, 6, hashes.SHA1(), 30).generate(time.time()).decode()}
    db.commit()
    return person.id, {"Token": create_access_token(person.id, role=role)}, verification


def test_admin_routes_require_operator_permission_for_every_method(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "EXCHANGE_BETTING_ENABLED", True)
    from app.api.v1 import cricket
    def unexpected_fetch(*_):
        raise AssertionError("Operator status route must not start a provider fetch")

    monkeypatch.setattr(cricket.CricketService, "sync_live_matches", unexpected_fetch)
    by_role = {role: actor(db_session, role)[1] for role in ("PLAYER", "ADMIN", "SUPER_ADMIN")}
    routes = [
        (method, re.sub(r"\{[^}]+\}", "1", path))
        for path, operations in app.openapi()["paths"].items()
        if "/admin/" in path or path.endswith(("/projection/metrics", "/cricket/sync", "/settle", "/void"))
        for method in operations if method in {"get", "post", "put", "patch", "delete"}
    ]
    assert len(routes) >= 35
    missing_mfa = {
        "/api/admin/users/status", "/api/admin/wallet/adjust", "/api/admin/deposits/verify-utr",
        "/api/admin/withdrawals/review", "/api/admin/withdrawals/1/approve", "/api/admin/withdrawals/1/reject",
        "/api/admin/withdrawals/1/mark-paid", "/api/admin/withdrawals/1/processing", "/api/admin/withdrawals/1/failed",
    }
    for method, path in routes:
        for role, headers in by_role.items():
            response = client.request(method, path, headers=headers, json={} if method != "get" else None)
            message = response.json().get("message")
            if role == "PLAYER":
                assert response.status_code == 403 and message == "Administrative permissions required", (method, path)
            elif path in missing_mfa:
                assert response.status_code == 403 and "authenticator" in message, (method, path, role)
            else:
                assert message != "Administrative permissions required", (method, path, role)


def test_super_admin_changes_roles_with_mfa_and_old_player_session_cannot_manage_users(client, db_session):
    player, old_headers, _ = actor(db_session, "PLAYER", enroll=True)
    _, admin, _ = actor(db_session, "ADMIN")
    _, super_admin, verification = actor(db_session, "SUPER_ADMIN", enroll=True)
    body = {"userId": player, "role": "ADMIN"}
    url = "/api/admin/users/status"
    assert client.post(url, headers=admin, json=body).status_code == 403
    assert client.post(url, headers=super_admin, json=body).status_code == 403
    verified = {**body, "adminVerification": verification}
    assert client.post(url, headers=super_admin, json=verified).json()["data"]["role"] == "ADMIN"
    assert client.get("/api/admin/users", headers=old_headers).status_code == 403
    response = client.post(url, headers=super_admin, json={**verified, "role": "PLAYER"})
    assert response.status_code == 403
    assert db_session.scalar(select(AuditLog.id).where(AuditLog.action == "UPDATE_USER_ROLE")) is not None
    legacy_guest = db_session.get(User, player)
    legacy_guest.is_guest = True
    db_session.commit()
    guest_operator = {"Token": create_access_token(player, role="ADMIN")}
    assert client.get("/api/admin/users", headers=guest_operator).status_code == 403


def test_wallet_adjustment_requires_password_totp_and_another_user(client, db_session):
    admin_id, admin, verification = actor(db_session, "ADMIN", enroll=True)
    player, _, _ = actor(db_session, "PLAYER")
    body = {"userId": admin_id, "requestId": uuid4().hex, "amount": 50, "reason": "Local fixture"}
    url = "/api/admin/wallet/adjust"
    assert client.post(url, headers=admin, json={**body, "adminVerification": verification}).status_code == 403
    body["userId"] = player
    assert client.post(url, headers=admin, json=body).status_code == 403
    assert client.post(url, headers=admin, json={**body, "adminVerification": {
        **verification, "password": secrets.token_urlsafe(24),
    }}).status_code == 403
    assert client.post(url, headers=admin, json={**body, "adminVerification": verification}).json()["status"] == 200
    assert db_session.scalar(select(WalletLedger.amount).where(WalletLedger.user_id == player)) == 50
    assert db_session.scalar(select(AuditLog.id).where(AuditLog.action == "WALLET_ADJUSTMENT")) is not None


def test_idor_cannot_read_another_players_order_or_mark_their_mail(client, db_session):
    owner, owner_headers, _ = actor(db_session, "PLAYER")
    _, other, _ = actor(db_session, "PLAYER")
    order_id = "ORD" + uuid4().hex
    withdrawal_id = "WTH" + uuid4().hex
    mail = MailMessage(user_id=owner, title="Private", content="Private fixture")
    method = PayoutMethod(user_id=owner, type="UPI", account_holder="Fixture")
    db_session.add(method)
    db_session.flush()
    db_session.add(WithdrawalOrder(
        order_id=withdrawal_id, user_id=owner, payout_method_id=method.id, amount=100,
    ))
    db_session.add_all([mail, PaymentOrder(
        order_id=order_id, user_id=owner, amount=100, pay_channel="UPI_PAYTM", status="PENDING",
        expire_time=datetime.utcnow() + timedelta(minutes=5),
    )])
    db_session.commit()
    response = client.post("/api/account/show/order", headers=other, json={"orderId": order_id, "type": "DEPOSIT"})
    assert not response.json().get("data")
    assert client.post("/api/account/show/order", headers=owner_headers, json={"orderId": order_id}).json()["data"]["orderId"] == order_id
    assert not client.get(f"/api/withdrawals/{withdrawal_id}", headers=other).json().get("data")
    assert client.get(f"/api/withdrawals/{withdrawal_id}", headers=owner_headers).json()["data"]["withdrawalId"] == withdrawal_id
    client.post("/api/bonus-console/withdrawalNew/deletePayType", headers=other, json={"id": method.id})
    db_session.refresh(method)
    assert not method.is_deleted
    response = client.post("/api/mail/read", headers=other, json={"mailId": mail.id})
    assert response.status_code == 200
    db_session.refresh(mail)
    assert not mail.is_read
