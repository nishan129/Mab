from concurrent.futures import ThreadPoolExecutor
import secrets
from threading import Barrier
from time import time

import pytest
from sqlalchemy import func, select

from app.models.user import User, UserCredential
from app.models.wallet import Wallet

SIGNUP = "/api/account/register"
LOGIN = "/api/account/phone/login"
PHONE = "+12025550161"


def test_verified_signup_keeps_sat_password_login(client, db_session, firebase_signup, monkeypatch):
    password = secrets.token_urlsafe(26)
    body = firebase_signup({"phone": PHONE, "pwd": password, "signupUserId": " New.Player "})
    response = client.post(SIGNUP, json=body)
    assert response.json()["status"] == 200
    assert response.json()["data"]["signupUserId"] == "new.player"
    assert not response.cookies
    user_id = response.json()["data"]["userId"]
    assert db_session.scalar(select(User.mobile).where(User.id == user_id)) == PHONE[1:]
    assert db_session.scalar(select(Wallet.id).where(Wallet.user_id == user_id))
    stored = db_session.scalar(select(UserCredential.credential_hash).where(
        UserCredential.user_id == user_id, UserCredential.identity_type == "PHONE_PASSWORD",
    ))
    assert stored.startswith("$argon2id$")

    def unexpected_provider_call():
        pytest.fail("Password login must not contact Firebase")

    monkeypatch.setattr("app.services.firebase_phone._certificates", unexpected_provider_call)
    assert client.post(LOGIN, json={"phone": PHONE, "pwd": password}).json()["status"] == 200


@pytest.mark.parametrize("failure", ["missing", "unknown-key", "wrong-audience", "wrong-provider",
                                     "old-proof", "different-number", "expired-token", "wrong-issuer"])
def test_signup_rejects_invalid_phone_proof_without_creating_account(client, db_session, firebase_signup, failure):
    now = int(time())
    variants = {
        "wrong-audience": {"aud": "other-firebase-project"},
        "wrong-issuer": {"iss": "https://securetoken.google.com/other-firebase-project"},
        "wrong-provider": {"firebase": {"sign_in_provider": "password"}},
        "old-proof": {"auth_time": now - 601},
        "different-number": {"phone_number": "+12025550162"},
        "expired-token": {"exp": now - 1},
    }
    body = firebase_signup({"phone": PHONE, "pwd": secrets.token_urlsafe(26)},
                           claims=variants.get(failure), kid="unknown" if failure == "unknown-key" else "fixture")
    if failure == "missing":
        del body["firebaseIdToken"]
    response = client.post(SIGNUP, json=body)
    assert response.json()["status"] != 200
    assert db_session.scalar(select(User.id).where(User.mobile == PHONE[1:])) is None


def test_signup_validation_does_not_return_credentials(client, firebase_signup):
    body = firebase_signup({"phone": PHONE, "pwd": secrets.token_urlsafe(26)})
    original = body["firebaseIdToken"]
    response = client.post(SIGNUP, json={**body, "firebaseIdToken": {"invalid": original}, "signupUserId": "/"})
    assert response.json()["status"] == 400
    assert original not in response.text and body["pwd"] not in response.text


def test_phone_and_case_normalized_user_id_are_unique(client, firebase_signup):
    password = secrets.token_urlsafe(26)
    first = firebase_signup({"phone": PHONE, "pwd": password, "signupUserId": "player.test"})
    assert client.post(SIGNUP, json=first).json()["status"] == 200
    second = firebase_signup({"phone": "+12025550162", "pwd": password, "signupUserId": "Player.TEST"})
    assert client.post(SIGNUP, json=second).json()["messageCode"] == "ERR_SIGNUP_USER_ID_EXISTS"
    assert client.post(SIGNUP, json={**first, "signupUserId": "other.player"}).json()["messageCode"] == "ERR_ACCOUNT_EXISTS"


def test_parallel_signups_with_same_user_id_create_one_account(client, db_session, firebase_signup):
    password = secrets.token_urlsafe(26)
    requests = [firebase_signup({"phone": phone, "pwd": password, "signupUserId": "same.player"})
                for phone in (PHONE, "+12025550162")]
    barrier = Barrier(2)

    def signup(body):
        barrier.wait(timeout=5)
        return client.post(SIGNUP, json=body).json()["status"]

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sorted(executor.map(signup, requests)) == [200, 409]
    assert db_session.scalar(select(func.count()).select_from(User).where(User.signup_user_id == "same.player")) == 1


def test_legacy_sms_login_and_binding_are_unavailable_even_if_enabled(client, monkeypatch):
    monkeypatch.setattr("app.config.settings.SMS_OTP_ENABLED", True)
    body = {"phone": PHONE}
    for route in ("/sendSMS", "/phone/sms/login", "/bind/phone/send", "/bind/phone"):
        assert client.post(f"/api/account{route}", json=body).status_code == 404
