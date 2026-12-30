import os
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
from uuid import uuid4

import bcrypt
import pytest
from fastapi import HTTPException
from redis import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry
from sqlalchemy import func, select

from app.config import settings
from app.core.exceptions import UnauthorizedException
from app.core.security import create_access_token, decode_refresh_token, decode_token, get_password_hash, verify_password
from app.models.auth_state import RefreshToken, SmsVerificationChallenge
from app.models.payment import PaymentOrder
from app.models.user import User, UserCredential
from app.models.wallet import Wallet, WalletLedger
from app.services import request_limits
from app.services.auth_service import AuthService


@pytest.fixture
def live_rate_redis(monkeypatch):
    dsn = os.environ.get("SAT_PHASE3_REDIS_URL")
    if not dsn:
        pytest.skip("Phase 3 integration requires isolated local Redis DB 15")
    url = urlsplit(dsn)
    assert url.scheme == "redis" and url.hostname in {"localhost", "127.0.0.1", "::1"} and url.path == "/15"
    redis = Redis.from_url(dsn, socket_connect_timeout=1, socket_timeout=1, retry=Retry(NoBackoff(), 0))
    assert redis.ping()
    monkeypatch.setattr(request_limits, "_client", lambda: redis)
    yield redis
    redis.close()


def _player(db, phone=None, password_hash=None):
    user = User(mobile=phone, status="ACTIVE", role="PLAYER")
    db.add(user)
    db.flush()
    db.add(Wallet(user_id=user.id))
    if password_hash:
        db.add(UserCredential(user_id=user.id, identity_type="PHONE_PASSWORD", identifier=phone,
                              credential_hash=password_hash))
    db.commit()
    return user.id


def test_new_hash_is_argon2id_with_random_salt_and_rejects_wrong_password():
    password = secrets.token_urlsafe(27)
    first, second = get_password_hash(password), get_password_hash(password)
    assert first.startswith("$argon2id$") and first != second
    assert verify_password(password, first)
    assert not verify_password(secrets.token_urlsafe(27), first)
    assert not verify_password(password, "$argon2id$invalid")


def test_password_login_upgrades_existing_bcrypt_once(client, db_session):
    password = secrets.token_urlsafe(27)
    phone = "12025550141"
    legacy = bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=10)).decode()
    user_id = _player(db_session, phone, legacy)

    def current_hash():
        db_session.expire_all()
        return db_session.scalar(select(UserCredential.credential_hash).where(UserCredential.user_id == user_id))

    payload = {"phone": phone, "pwd": password}
    assert client.post("/api/account/phone/login", json={**payload, "pwd": secrets.token_urlsafe(27)}).json()["status"] != 200
    assert secrets.compare_digest(current_hash(), legacy)
    assert client.post("/api/account/phone/login", json=payload).json()["status"] == 200
    migrated = current_hash()
    assert migrated.startswith("$argon2id$") and verify_password(password, migrated)
    assert client.post("/api/account/phone/login", json=payload).json()["status"] == 200
    assert secrets.compare_digest(current_hash(), migrated)


def test_registration_and_password_change_store_argon2id(client, db_session, firebase_signup, signup_password):
    phone = "12025550142"
    first, second = signup_password, secrets.token_urlsafe(27)
    assert client.post("/api/account/register", json=firebase_signup({"phone": phone, "pwd": first})).json()["status"] == 200
    db_session.expire_all()
    credential = db_session.scalar(select(UserCredential).where(UserCredential.identifier == phone))
    assert credential.credential_hash.startswith("$argon2id$")
    headers = {"Token": create_access_token(credential.user_id)}
    assert client.post("/api/account/md/passwd", headers=headers,
                       json={"oldPwd": first, "newPwd": second}).json()["status"] == 200
    db_session.refresh(credential)
    assert credential.credential_hash.startswith("$argon2id$") and verify_password(second, credential.credential_hash)
    assert not verify_password(first, credential.credential_hash)


def test_refresh_rotation_keeps_the_original_deadline_for_both_tokens(db_session, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_ABSOLUTE_SESSION_DAYS", 1)
    user_id = _player(db_session)
    started = datetime.utcnow() - timedelta(days=1, minutes=-2)
    raw = AuthService.issue_refresh_token(db_session, user_id, str(uuid4()), None, None, started_at=started)
    rotated = AuthService.rotate_refresh_token(db_session, raw, None, None)
    again = AuthService.rotate_refresh_token(db_session, rotated["refresh_token"], None, None)
    deadline = int(AuthService.session_deadline(started).replace(tzinfo=timezone.utc).timestamp())
    for tokens in (rotated, again):
        assert decode_refresh_token(tokens["refresh_token"])["exp"] == deadline
        assert decode_token(tokens["access_token"])["exp"] == deadline
    assert set(db_session.scalars(select(RefreshToken.session_started_at).where(RefreshToken.user_id == user_id))) == {started}


def test_legacy_refresh_cannot_rotate_past_the_family_deadline(db_session, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_ABSOLUTE_SESSION_DAYS", 1)
    user_id = _player(db_session)
    family_id = str(uuid4())
    raw = AuthService.issue_refresh_token(db_session, user_id, family_id, None, None)
    old_start = datetime.utcnow() - timedelta(days=2)
    db_session.add(RefreshToken(
        user_id=user_id, family_id=family_id, token_hash=secrets.token_hex(32),
        session_started_at=old_start, expires_at=datetime.utcnow(), used_at=datetime.utcnow(),
    ))
    db_session.commit()
    with pytest.raises(UnauthorizedException):
        AuthService.rotate_refresh_token(db_session, raw, None, None)
    assert db_session.scalar(select(func.count()).select_from(RefreshToken)) == 2


def test_redis_budget_is_atomic_across_clients_and_expires(live_rate_redis, monkeypatch):
    bucket = f"test-{uuid4().hex}"
    alternate = Redis(connection_pool=live_rate_redis.connection_pool)
    clients = iter([live_rate_redis, alternate] * 9)
    monkeypatch.setattr(request_limits, "_client", lambda: next(clients))

    def attempt(index):
        try:
            request_limits.reserve(bucket, f"client-{index}", "same-account", policy=(3, 4, 20))
            return 200
        except HTTPException as exc:
            assert exc.headers.get("Retry-After")
            return exc.status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(attempt, range(16)))
    assert outcomes.count(200) == 4 and outcomes.count(429) == 12
    time.sleep(3.1)
    assert attempt(16) == 200


def test_login_and_registration_share_ip_budgets_across_identities(client, live_rate_redis, monkeypatch, firebase_signup, signup_password):
    monkeypatch.setitem(request_limits.POLICIES, "login", (60, 2, 2))
    monkeypatch.setitem(request_limits.POLICIES, "register", (60, 1, 1))
    password = secrets.token_urlsafe(27)
    phones = ("12025550151", "12025550152", "12025550153")
    login = "/api/account/phone/login"
    for phone in phones[:2]:
        assert client.post(login, json={"phone": phone, "pwd": password}).status_code == 200
    assert client.post(login, json={"phone": phones[2], "pwd": password},
                       headers={"X-Forwarded-For": "192.0.2.7"}).status_code == 429
    for index, phone in enumerate(phones[:2]):
        response = client.post("/api/account/register", json=firebase_signup({"phone": phone, "pwd": signup_password}))
        assert response.status_code == (200 if not index else 429)


def test_money_and_signup_routes_fail_closed_during_redis_outage(client, db_session, monkeypatch, firebase_signup, signup_password):
    closed_socket = Redis(host="127.0.0.1", port=1, db=15, socket_connect_timeout=0.2, retry=Retry(NoBackoff(), 0))
    monkeypatch.setattr(request_limits, "_client", lambda: closed_socket)
    user_id = _player(db_session)
    headers = {"Token": create_access_token(user_id)}
    responses = [
        client.post("/api/account/register", json=firebase_signup({"phone": "12025550164", "pwd": signup_password})),
        client.post("/api/pay/scrNew/createscr", headers=headers, json={"amount": 100, "payChannel": "UPI_PAYTM"}),
        client.post("/api/pay/vault/transfer-in?amount=10", headers=headers),
        client.post("/api/aviator/bet", headers=headers, json={}),
    ]
    assert all(response.status_code == 503 for response in responses)
    for model in (PaymentOrder, SmsVerificationChallenge):
        assert db_session.scalar(select(func.count()).select_from(model)) == 0
    assert db_session.scalar(select(func.count()).select_from(WalletLedger).where(WalletLedger.user_id == user_id)) == 0
