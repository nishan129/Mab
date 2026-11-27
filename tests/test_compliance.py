import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_age_verification_restriction(client: AsyncClient):
    # Underage user (< 18) must be blocked
    underage_payload = {
        "phone": "919000111222",
        "pwd": "password123",
        "age": 16,
        "state": "Maharashtra"
    }
    res = await client.post("/api/account/phone/login", json=underage_payload)
    assert res.json()["status"] == 403
    assert "18+" in res.json()["message"]


@pytest.mark.asyncio
async def test_prohibited_jurisdiction_restriction(client: AsyncClient):
    # User from restricted state (e.g. Telangana, Andhra Pradesh) must be rejected
    restricted_payload = {
        "phone": "919000333444",
        "pwd": "password123",
        "age": 25,
        "state": "Telangana"
    }
    res = await client.post("/api/account/phone/login", json=restricted_payload)
    assert res.json()["status"] == 403
    assert "restricted" in res.json()["message"].lower()


@pytest.mark.asyncio
async def test_responsible_gambling_limits_and_exclusion(client: AsyncClient):
    reg_res = await client.post("/api/account/phone/login", json={"phone": "919000555666", "pwd": "pwd123password"})
    token = reg_res.json()["data"]["acv"]
    headers = {"Token": token}

    # 1. Set daily deposit limit to ₹500
    limit_res = await client.post(
        "/api/compliance/limits",
        headers=headers,
        json={"dailyDepositLimit": 500.0}
    )
    assert limit_res.status_code == 200
    assert limit_res.json()["status"] == 200

    # 2. Attempt deposit of ₹1000 (exceeds ₹500 limit)
    dep_fail = await client.post(
        "/api/pay/scrNew/createscr",
        headers=headers,
        json={"amount": 1000, "payChannel": "UPI_PAYTM"}
    )
    assert dep_fail.json()["status"] == 400
    assert "limit" in dep_fail.json()["message"].lower()

    # 3. Apply temporary self-exclusion
    excl_res = await client.post(
        "/api/compliance/self-exclusion",
        headers=headers,
        json={"durationDays": 7, "reason": "Taking a break"}
    )
    assert excl_res.status_code == 200
    assert excl_res.json()["status"] == 200

    # 4. Attempt to access account - should be blocked with Status 8 (Account Hold)
    info_res = await client.post("/api/account/info", headers=headers)
    assert info_res.json()["status"] == 8
