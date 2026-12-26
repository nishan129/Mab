from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from decimal import Decimal
import secrets
from threading import Barrier
from uuid import uuid4

from fastapi import HTTPException
import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.core.security import create_access_token
from app.init_seed import seed_database
from app.models.activity import DailyRewardClaim
from app.models.auth_state import SmsVerificationChallenge
from app.models.user import User, UserCredential
from app.models.wallet import Wallet, WalletLedger
from app.services import reward_claims, sms_verification
from app.services.activity_service import ActivityService
from app.services.fantasy_service import FantasyService
from app.services.wallet_ledger_service import WalletLedgerService


def create_player(db, phone=None, guest=False):
    user = User(mobile=phone, is_guest=guest, role="PLAYER", status="ACTIVE")
    db.add(user)
    db.flush()
    db.add(Wallet(user_id=user.id))
    if guest:
        db.add(UserCredential(user_id=user.id, identity_type="GUEST_KEY", identifier=uuid4().hex))
    db.commit()
    return user.id


class FakeSmsProvider:
    def __init__(self):
        self.code = None

    def send_verification_code(self, phone, code):
        self.code = code


@pytest.fixture
def sms(monkeypatch):
    monkeypatch.setattr(settings, "SMS_OTP_ENABLED", True)
    provider = FakeSmsProvider()
    monkeypatch.setattr(sms_verification, "get_sms_provider", lambda: provider)
    challenge = secrets.token_urlsafe(24)

    def local_turnstile(url, *, data, **kwargs):
        return httpx.Response(200, json={"success": secrets.compare_digest(data["response"], challenge)},
                              request=httpx.Request("POST", url))

    monkeypatch.setattr("app.api.v1.auth.httpx.post", local_turnstile)
    return provider, challenge


def test_sms_and_rewards_are_disabled_by_default(client, db_session, monkeypatch):
    def unexpected_delivery():
        pytest.fail("The disabled route must not request a provider")

    monkeypatch.setattr(sms_verification, "get_sms_provider", unexpected_delivery)
    user_id = create_player(db_session)
    headers = {"Token": create_access_token(user_id)}
    body = {"phone": "2025550110", "code": None}
    for path in ("/sendSMS", "/phone/sms/login", "/bind/phone/send", "/bind/phone"):
        assert client.post(f"/api/account{path}", json=body, headers=headers).status_code == 404
    for path in ("/api/v1/activity/spin-wheel", "/api/og/game/dream11/free-pass/spin"):
        assert client.post(path, headers=headers).status_code == 503
    assert db_session.scalar(select(func.count()).select_from(DailyRewardClaim)) == 0


def test_sms_requires_turnstile_and_consumes_a_hashed_code_once(client, db_session, sms):
    provider, challenge = sms
    phone = "12025550110"
    create_player(db_session, phone)
    send = "/api/account/sendSMS"
    login = "/api/account/phone/sms/login"
    assert client.post(send, json={"phone": phone}).json()["messageCode"] == "ERR_TURNSTILE_REQUIRED"
    assert client.post(send, json={"phone": phone, "turnstileToken": challenge}).json()["status"] == 200
    code = provider.code
    row = db_session.get(SmsVerificationChallenge, (phone, sms_verification.LOGIN_SCOPE))
    assert row is not None and len(row.code_hash) == 64 and len(code) == 8
    assert not secrets.compare_digest(row.code_hash, code)
    assert client.post(login, json={"phone": phone, "code": code}).json()["messageCode"] == "ERR_TURNSTILE_REQUIRED"
    payload = {"phone": phone, "code": code, "turnstileToken": challenge}
    assert client.post(login, json=payload).json()["status"] == 200
    assert client.post(login, json=payload).status_code == 400


def test_expiry_and_resend_cannot_reset_phone_attempts(client, db_session, sms, monkeypatch):
    provider, challenge = sms
    phone = "12025550110"
    create_player(db_session, phone)
    body = {"phone": phone, "turnstileToken": challenge}
    monkeypatch.setattr(sms_verification, "ATTEMPT_LIMITS", (1, 30))
    assert client.post("/api/account/sendSMS", json=body).status_code == 200
    row = db_session.get(SmsVerificationChallenge, (phone, sms_verification.LOGIN_SCOPE))
    row.expires_at = datetime.utcnow() - timedelta(seconds=1)
    db_session.commit()
    expired = {**body, "code": provider.code}
    assert client.post("/api/account/phone/sms/login", json=expired).status_code == 400
    assert client.post("/api/account/sendSMS", json=body).status_code == 200
    fresh = {**body, "code": provider.code}
    assert client.post("/api/account/phone/sms/login", json=fresh).status_code == 429


def test_sms_send_and_verify_share_limits_across_phones_or_ips(db_session, sms, monkeypatch):
    monkeypatch.setattr(sms_verification, "SEND_LIMITS", (1, 1))
    monkeypatch.setattr(sms_verification, "ATTEMPT_LIMITS", (1, 1))
    phone, other = "12025550110", "12025550111"
    ip, other_ip = "192.0.2.1", "192.0.2.2"
    login = sms_verification.LOGIN_SCOPE
    sms_verification.send_code(db_session, phone, login, ip)
    for tested_phone, tested_ip in ((phone, other_ip), (other, ip)):
        with pytest.raises(HTTPException) as limited:
            sms_verification.send_code(db_session, tested_phone, login, tested_ip)
        assert limited.value.status_code == 429
    with pytest.raises(HTTPException) as invalid:
        sms_verification.consume_code(db_session, phone, login, None, ip)
    assert invalid.value.status_code == 400
    for tested_phone, tested_ip in ((phone, other_ip), (other, ip)):
        with pytest.raises(HTTPException) as limited:
            sms_verification.consume_code(db_session, tested_phone, login, None, tested_ip)
        assert limited.value.status_code == 429


def test_sms_delivery_failure_invalidates_challenge(client, db_session, sms, monkeypatch):
    provider, challenge = sms
    phone = "12025550110"

    def delivery_failed(*_args):
        raise httpx.ConnectError("Simulated outage")

    monkeypatch.setattr(provider, "send_verification_code", delivery_failed)
    response = client.post("/api/account/sendSMS", json={"phone": phone, "turnstileToken": challenge})
    assert response.status_code == 503
    assert db_session.get(SmsVerificationChallenge, (phone, sms_verification.LOGIN_SCOPE)) is None


def test_phone_binding_is_purpose_and_account_scoped(client, db_session, sms):
    provider, challenge = sms
    first = create_player(db_session, guest=True)
    second = create_player(db_session, guest=True)
    headers = {"Token": create_access_token(first)}
    other_headers = {"Token": create_access_token(second)}
    body = {"phone": "12025550110", "turnstileToken": challenge}
    send = "/api/account/bind/phone/send"
    bind = "/api/account/bind/phone"
    login = "/api/account/phone/sms/login"
    assert client.post(send, headers=headers, json=body).json()["status"] == 200
    verify = {**body, "code": provider.code}
    assert client.post(login, json=verify).status_code == 400
    assert client.post(bind, headers=other_headers, json=verify).status_code == 400
    assert client.post(bind, headers=headers, json=verify).json()["status"] == 200
    assert client.post(bind, headers=headers, json=verify).status_code == 400
    assert db_session.get(User, first).mobile == "12025550110"
    assert db_session.get(User, second).mobile is None
    assert not db_session.scalar(select(UserCredential.id).where(UserCredential.user_id == first))


def test_phone_binding_conflict_rolls_back_otp_consumption(client, db_session, sms):
    provider, challenge = sms
    phone = "12025550110"
    owner = create_player(db_session, phone)
    guest = create_player(db_session, guest=True)
    headers = {"Token": create_access_token(guest)}
    body = {"phone": phone, "turnstileToken": challenge}
    assert client.post("/api/account/bind/phone/send", headers=headers, json=body).json()["status"] == 200
    response = client.post("/api/account/bind/phone", headers=headers, json={**body, "code": provider.code})
    assert response.status_code == 409
    assert db_session.get(SmsVerificationChallenge, (phone, sms_verification.binding_scope(guest))) is not None
    assert db_session.get(User, owner).mobile == phone
    assert db_session.get(User, guest).mobile is None


def test_sms_login_does_not_issue_admin_session(client, db_session, sms, admin_login_payload):
    provider, challenge = sms
    phone = admin_login_payload["phone"]
    body = {"phone": phone, "turnstileToken": challenge}
    assert client.post("/api/account/sendSMS", json=body).json()["status"] == 200
    response = client.post("/api/account/phone/sms/login", json={**body, "code": provider.code})
    assert response.json()["messageCode"] == "ERR_SMS_LOGIN_UNAVAILABLE"
    assert settings.AUTH_COOKIE_NAME not in response.cookies


def test_concurrent_otp_consumption_accepts_only_one_request(db_session, sms):
    provider, _ = sms
    phone, ip = "12025550110", "192.0.2.1"
    login = sms_verification.LOGIN_SCOPE
    sms_verification.send_code(db_session, phone, login, ip)
    barrier = Barrier(2)
    sessions = sessionmaker(bind=db_session.get_bind())

    def verify():
        with sessions() as db:
            barrier.wait(timeout=5)
            try:
                sms_verification.consume_code(db, phone, login, provider.code, ip)
                db.commit()
                return 200
            except HTTPException as exc:
                return exc.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: verify(), range(2))) == [200, 400]


@pytest.mark.parametrize(("flag", "operation", "entry"), [
    ("SPIN_WHEEL_ENABLED", ActivityService.spin_wheel, "BONUS_CREDIT"),
    ("FANTASY_FREE_PASS_ENABLED", FantasyService.spin_free_pass, "FANTASY_PRIZE"),
])
def test_reward_concurrent_requests_only_credit_once(db_session, monkeypatch, flag, operation, entry):
    user_id = create_player(db_session)
    monkeypatch.setattr(settings, flag, True)
    monkeypatch.setattr("secrets.randbelow", lambda upper: 90)
    monkeypatch.setattr("secrets.choice", lambda prizes: prizes[1])
    barrier = Barrier(2)
    sessions = sessionmaker(bind=db_session.get_bind())

    def claim(key):
        with sessions() as db:
            barrier.wait(timeout=5)
            try:
                operation(db, user_id, key)
                return 200
            except HTTPException as exc:
                return exc.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(claim, (None, uuid4().hex))) == [200, 409]
    assert db_session.scalar(select(func.count()).select_from(DailyRewardClaim)) == 1
    amounts = list(db_session.scalars(select(WalletLedger.amount).where(
        WalletLedger.user_id == user_id, WalletLedger.entry_type == entry,
    )))
    assert amounts == [Decimal("10.00")]


def test_rewards_are_independent_and_reset_on_utc_day(db_session, monkeypatch):
    user_id = create_player(db_session)
    monkeypatch.setattr(settings, "SPIN_WHEEL_ENABLED", True)
    monkeypatch.setattr(settings, "FANTASY_FREE_PASS_ENABLED", True)
    monkeypatch.setattr(reward_claims, "utc_day", lambda: date(2026, 12, 31))
    monkeypatch.setattr("secrets.choice", lambda prizes: prizes[0])  # A non-cash outcome also consumes the claim.
    ActivityService.spin_wheel(db_session, user_id)
    FantasyService.spin_free_pass(db_session, user_id)
    with pytest.raises(HTTPException) as duplicate:
        FantasyService.spin_free_pass(db_session, user_id)
    assert duplicate.value.status_code == 409
    monkeypatch.setattr(reward_claims, "utc_day", lambda: date(2027, 1, 1))
    ActivityService.spin_wheel(db_session, user_id)
    FantasyService.spin_free_pass(db_session, user_id)
    assert db_session.scalar(select(func.count()).select_from(DailyRewardClaim)) == 4


def test_reward_ledger_failure_rolls_back_entitlement(db_session, monkeypatch):
    user_id = create_player(db_session)
    monkeypatch.setattr(settings, "SPIN_WHEEL_ENABLED", True)
    post = WalletLedgerService.post

    def fail_after_post(*args, **kwargs):
        post(*args, **kwargs)
        raise RuntimeError("Simulated ledger failure before commit")

    with monkeypatch.context() as patch:
        patch.setattr(WalletLedgerService, "post", staticmethod(fail_after_post))
        with pytest.raises(RuntimeError):
            ActivityService.spin_wheel(db_session, user_id, "test-retry")
    assert db_session.scalar(select(func.count()).select_from(DailyRewardClaim)) == 0
    assert db_session.scalar(select(Wallet.cash_balance).where(Wallet.user_id == user_id)) == 0
    ActivityService.spin_wheel(db_session, user_id, "test-retry")
    assert db_session.scalar(select(func.count()).select_from(DailyRewardClaim)) == 1


def test_demo_seeder_rejects_production_before_accessing_db(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    with pytest.raises(RuntimeError, match="seeding is disabled"):
        seed_database(None)
