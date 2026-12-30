import hashlib
import hmac
import json

from pydantic import SecretStr
from sqlalchemy import select

from app.config import settings
from app.models.payment import PaymentOrder
from app.models.wallet import Wallet, WalletLedger
from app.services.payment_providers import STUB_GATEWAY_PROVIDER
from app.services.wallet_ledger_service import WalletLedgerService


def test_stub_gateway_webhook_verifies_signature_and_settles_deposit(client, db_session, monkeypatch, firebase_signup, signup_password):
    monkeypatch.setattr(settings, "PAYMENT_WEBHOOK_SECRET", SecretStr("phase6-test-hook-secret"))
    monkeypatch.setattr(settings, "PAYMENT_STUB_ENABLED", True)
    client.post("/api/account/register", json=firebase_signup({"phone": "919222333444", "pwd": signup_password, "age": 22}))
    login = client.post("/api/account/phone/login", json={"phone": "919222333444", "pwd": signup_password})
    assert login.status_code == 200

    created = client.post("/api/pay/scrNew/createscr", headers={"X-Idempotency-Key": "stub-gateway-order-0001"},
        json={"amount": 300, "payChannel": "STUB_GATEWAY"})
    assert created.status_code == 200
    order_id = created.json()["data"]["orderId"]
    order = db_session.get(PaymentOrder, order_id)
    assert order.gateway_reference.startswith("stub_")

    body = json.dumps({"orderId": order_id, "gatewayReference": order.gateway_reference,
        "amount": "300.00", "currency": "INR", "status": "PAID"}, separators=(",", ":")).encode()
    signature = hmac.new(b"phase6-test-hook-secret", body, hashlib.sha256).hexdigest()
    rejected = client.post("/api/payments/stub/webhook", content=body,
        headers={"Content-Type": "application/json", "X-Gateway-Signature": "bad"})
    assert rejected.status_code == 401

    settled = client.post("/api/payments/stub/webhook", content=body,
        headers={"Content-Type": "application/json", "X-Gateway-Signature": signature})
    assert settled.status_code == 200
    assert settled.json()["data"]["status"] == "APPROVED"
    assert client.post("/api/payments/stub/webhook", content=body,
        headers={"Content-Type": "application/json", "X-Gateway-Signature": signature}).status_code == 200

    wallet = db_session.execute(select(Wallet).where(Wallet.user_id == order.user_id)).scalars().one()
    assert float(wallet.cash_balance) == 300.0
    assert float(wallet.deposit_balance) == 300.0
    rows = db_session.execute(select(WalletLedger).where(WalletLedger.wallet_id == wallet.id)).scalars().all()
    assert len(rows) == 2
    assert WalletLedgerService.reconcile(db_session, wallet.id)[0]["mismatches"] == {}


def test_gateway_signature_uses_constant_time_comparison():
    secret = "test-secret"
    body = b'{"status":"PAID"}'
    signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    assert STUB_GATEWAY_PROVIDER.verify_webhook(body, signature, secret)
    assert not STUB_GATEWAY_PROVIDER.verify_webhook(body, signature[:-1] + "0", secret)
