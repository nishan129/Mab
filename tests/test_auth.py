from starlette.testclient import TestClient
from uuid import UUID


def test_phone_registration_and_login(client: TestClient):
    reg_payload = {
        "phone": "919876543210",
        "pwd": "correct-horse-battery",
        "isLogin": True,
        "age": 22,
        "state": "Maharashtra"
    }
    reg_res = client.post("/api/account/register", json={"phone": reg_payload["phone"], "pwd": reg_payload["pwd"], "age": reg_payload["age"]})
    assert reg_res.json()["status"] == 200
    data = reg_res.json()
    assert data["data"]["userId"] is not None
    public_id = data["data"]["user_id"]
    assert UUID(public_id).version == 7
    assert data["data"]["mobile"] == "919876543210"

    res = client.post("/api/account/phone/login", json=reg_payload)
    assert res.json()["status"] == 200
    token = res.json()["data"]["acv"]
    assert token == ""
    cookie = res.headers.get("set-cookie", "").lower()
    assert "httponly" in cookie and "samesite=lax" in cookie

    login_res = client.post("/api/account/phone/login", json=reg_payload)
    assert login_res.status_code == 200
    login_data = login_res.json()
    assert login_data["status"] == 200
    assert login_data["data"]["mobile"] == "919876543210"
    assert login_data["data"]["user_id"] == public_id
    assert login_data["data"]["userId"] == data["data"]["userId"]

    info_res = client.post("/api/account/info", headers={"Token": token})
    assert info_res.status_code == 200
    info_data = info_res.json()
    assert info_data["status"] == 200
    assert info_data["data"]["mobile"] == "919876543210"
    assert info_data["data"]["user_id"] == public_id
    assert info_data["data"]["userId"] == data["data"]["userId"]
    assert info_data["data"]["info"]["balance"] == 0.0

    bad_res = client.post("/api/account/phone/login", json={
        "phone": "919876543210",
        "pwd": "wrong_password"
    })
    assert bad_res.json()["status"] == 400


def test_guest_mode_login(client: TestClient):
    payload = {
        "loginType": "guest",
        "authKey": "persisted_guest_key_123"
    }
    res = client.post("/api/account/phone/login", json=payload)
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == 200
    assert data["data"]["userId"] is not None
    assert UUID(data["data"]["user_id"]).version == 7
    assert data["data"]["acv"] is not None

    token = data["data"]["acv"]
    info_res = client.post("/api/account/info", headers={"Token": token})
    assert info_res.json()["status"] == 200
    assert info_res.json()["data"]["user_id"] == data["data"]["user_id"]


def test_google_login_is_disabled_without_oidc_verification(client: TestClient):
    response = client.post("/api/account/phone/login", json={
        "loginType": "google", "credential": "arbitrary-client-controlled-value",
    })
    assert response.status_code == 200
    assert response.json()["messageCode"] == "ERR_GOOGLE_LOGIN_DISABLED"
    assert not response.headers.get_list("set-cookie")


def test_phone_login_errors_do_not_reveal_account_registration(client: TestClient):
    phone = "919811122233"
    client.post("/api/account/register", json={
        "phone": phone, "pwd": "S3curePassphrase", "age": 22,
    })
    known = client.post("/api/account/phone/login", json={"phone": phone, "pwd": "wrong-password"}).json()
    unknown = client.post("/api/account/phone/login", json={"phone": "919800011122", "pwd": "wrong-password"}).json()
    assert (known["status"], known["messageCode"], known["message"]) == (
        unknown["status"], unknown["messageCode"], unknown["message"])


def test_sms_otp_flow(client: TestClient):
    client.post("/api/account/register", json={"phone": "919888877777", "pwd": "pwd123password", "age": 22})
    sms_res = client.post("/api/account/sendSMS", json={"phone": "919888877777"})
    assert sms_res.status_code == 200
    assert sms_res.json()["status"] == 200

    login_res = client.post("/api/account/phone/sms/login", json={
        "phone": "919888877777",
        "code": 492018
    })
    assert login_res.status_code == 200
    data = login_res.json()
    assert data["status"] == 200
    assert data["data"]["mobile"] == "919888877777"


def test_login_refresh_and_logout_use_consistent_host_only_cookie_attributes(client: TestClient):
    payload = {"phone": "919800000123", "pwd": "correct-horse-battery", "age": 22, "isLogin": True}
    client.post("/api/account/register", json={"phone": payload["phone"], "pwd": payload["pwd"], "age": payload["age"]})
    login = client.post("/api/account/phone/login", json=payload)
    assert login.status_code == 200
    login_cookies = login.headers.get_list("set-cookie")
    assert len(login_cookies) == 2
    assert all("httponly" in cookie.lower() and "samesite=lax" in cookie.lower() for cookie in login_cookies)
    assert all("domain=" not in cookie.lower() for cookie in login_cookies)

    refresh = client.post("/api/auth/refresh")
    assert refresh.status_code == 200
    rotated_cookies = refresh.headers.get_list("set-cookie")
    assert len(rotated_cookies) == 2
    assert all("samesite=lax" in cookie.lower() and "httponly" in cookie.lower() for cookie in rotated_cookies)
    assert any("path=/api/auth/refresh" in cookie.lower() for cookie in rotated_cookies)

    logout = client.post("/api/account/logout")
    assert logout.status_code == 200
    cleared_cookies = logout.headers.get_list("set-cookie")
    assert any("sat_access_token" in cookie and "max-age=0" in cookie.lower() for cookie in cleared_cookies)
    assert any("sat_refresh_token" in cookie and "max-age=0" in cookie.lower() for cookie in cleared_cookies)
