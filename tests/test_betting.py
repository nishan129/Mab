import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_game_launch_and_single_wallet(client: AsyncClient):
    # Register player
    reg_res = await client.post("/api/account/phone/login", json={"phone": "919222333444", "pwd": "pwd123password"})
    token = reg_res.json()["data"]["acv"]
    user_id = reg_res.json()["data"]["userId"]
    headers = {"Token": token}

    # 1. Get game catalog
    catalog_res = await client.post("/api/get/game/list", json={"category": "SLOT"})
    assert catalog_res.status_code == 200
    games = catalog_res.json()["data"]["games"]
    assert len(games) > 0

    # 2. Launch game URL
    launch_res = await client.post(
        "/api/og/game/url",
        headers=headers,
        json={"gameId": "jili_cai_shen", "providerName": "JILI", "gameType": "SLOT"}
    )
    assert launch_res.status_code == 200
    assert "launch?token=" in launch_res.json()["data"]["url"]

    # 3. Direct provider launch (e.g. Evolution, PG Soft, JILI)
    evo_res = await client.post(
        "/api/bonus-console/evo/login",
        headers=headers,
        json={"gameId": "evo_crazy_time"}
    )
    assert evo_res.status_code == 200
    assert "launch?token=" in evo_res.json()["data"]["url"]

    # 4. S2S Provider Balance Callback
    bal_res = await client.post("/api/bonus-console/wallet/balance", json={"userId": user_id})
    assert bal_res.status_code == 200
    assert bal_res.json()["data"]["balance"] >= 0

    # 5. S2S Provider Debit Wager Callback
    debit_res = await client.post(
        "/api/bonus-console/wallet/debit",
        json={"userId": user_id, "gameId": "jili_cai_shen", "betAmount": 50, "transactionId": "tx_debit_1"}
    )
    assert debit_res.status_code == 200
    assert debit_res.json()["data"]["status"] == 200

    # 6. S2S Provider Credit Win Callback
    credit_res = await client.post(
        "/api/bonus-console/wallet/credit",
        json={"userId": user_id, "gameId": "jili_cai_shen", "winAmount": 200, "transactionId": "tx_credit_1"}
    )
    assert credit_res.status_code == 200
    assert credit_res.json()["data"]["status"] == 200

    # 7. Check Bet History
    hist_res = await client.post("/api/account/bets/hist", headers=headers, json={"timeRange": 0, "page": 1, "pageSize": 10})
    assert hist_res.status_code == 200
    history_list = hist_res.json()["data"]["historyList"]
    assert len(history_list) >= 1
    assert history_list[0]["bet"] == 50.0
    assert history_list[0]["win"] == 200.0
