import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_fantasy_cricket_lobby_and_contests(client: AsyncClient):
    # 1. Fetch public cricket lobby
    lobby_res = await client.get("/api/merchant/v3/lobby/public?currencyCode=INR")
    assert lobby_res.status_code == 200
    etag = lobby_res.headers.get("ETag")
    assert etag is not None
    data = lobby_res.json()
    assert len(data["data"]) >= 1
    match_card = data["data"][0]
    assert match_card["match"]["matchId"] == "cricket_ind_aus_2026"
    assert match_card["mega"]["entryFee"]["amount"] == "5"

    # 2. Test Conditional Request with If-None-Match returning HTTP 304
    cached_res = await client.get(
        "/api/merchant/v3/lobby/public?currencyCode=INR",
        headers={"If-None-Match": etag}
    )
    assert cached_res.status_code == 304

    # 3. Join contest with a user
    reg_res = await client.post("/api/account/phone/login", json={"phone": "919333444555", "pwd": "pwd123password"})
    token = reg_res.json()["data"]["acv"]
    headers = {"Token": token}

    join_res = await client.post(
        "/api/merchant/v2/lobby-card",
        headers=headers,
        json={
            "contestId": "pool_mega_100k",
            "team": ["IND_1", "IND_2", "IND_3", "AUS_1", "AUS_2"],
            "captain": "IND_1",
            "viceCaptain": "AUS_1"
        }
    )
    assert join_res.status_code == 200
    assert join_res.json()["status"] == 200
    assert join_res.json()["data"]["filledSpots"] == 14821

    # 4. Spin for Free Pass
    spin_res = await client.post("/api/og/game/dream11/free-pass/spin", headers=headers)
    assert spin_res.status_code == 200
    assert spin_res.json()["status"] == 200
    assert spin_res.json()["data"]["prize"] is not None
