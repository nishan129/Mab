import pytest
from starlette.testclient import TestClient


def test_admin_backoffice_operations(client: TestClient, admin_login_payload, admin_verification, firebase_signup, signup_password):
    # 1. Non-admin user login
    client.post("/api/account/register", json=firebase_signup({"phone": "919777888999", "pwd": signup_password, "age": 22}))
    player_res = client.post("/api/account/phone/login", json={"phone": "919777888999", "pwd": signup_password})
    player_token = player_res.json()["data"]["acv"]

    # Attempt to access admin endpoint with player token
    unauth_res = client.get("/api/admin/users", headers={"Token": player_token})
    assert unauth_res.json()["status"] == 403

    # 2. Login as Administrator
    admin_login = client.post("/api/account/phone/login", json=admin_login_payload)
    assert admin_login.status_code == 200
    admin_token = admin_login.json()["data"]["acv"]
    admin_headers = {"Token": admin_token}

    # 3. List Users
    users_res = client.get("/api/admin/users", headers=admin_headers)
    assert users_res.status_code == 200
    users_data = users_res.json()["data"]
    assert users_data["totalCount"] >= 1

    # 4. Create a deposit with UTR from player
    client.post("/api/account/phone/login", json={"phone": "919777888999", "pwd": signup_password})
    dep_res = client.post("/api/pay/scrNew/createscr", headers={"Token": player_token}, json={"amount": 1000, "payChannel": "UPI_PAYTM"})
    order_id = dep_res.json()["data"]["orderId"]
    client.post("/api/pay/add/utr", headers={"Token": player_token}, json={"orderId": order_id, "utr": "999888777666"})

    # 5. Admin lists pending deposits
    client.post("/api/account/phone/login", json=admin_login_payload)
    pending_dep_res = client.get("/api/admin/deposits/pending", headers=admin_headers)
    assert pending_dep_res.status_code == 200
    assert any(o["orderId"] == order_id for o in pending_dep_res.json()["data"])

    # 6. Admin verifies and approves UTR
    client.post("/api/account/phone/login", json=admin_login_payload)
    verify_res = client.post(
        "/api/admin/deposits/verify-utr",
        headers=admin_headers,
        json={"adminVerification": admin_verification, "orderId": order_id, "approved": True, "verifiedUtr": "999888777666", "verifiedAmount": 1000}
    )
    assert verify_res.status_code == 200
    assert verify_res.json()["data"]["status"] == "APPROVED"

    # 7. Check System Statistics
    stats_res = client.get("/api/admin/stats", headers=admin_headers)
    assert stats_res.status_code == 200
    stats = stats_res.json()["data"]
    assert stats["totalUsers"] >= 1
    assert stats["totalDepositsAmount"] >= 1000.0
