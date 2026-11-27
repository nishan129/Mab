import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_deposit_and_withdrawal_lifecycle(client: AsyncClient):
    # 1. Create a user
    reg_payload = {"phone": "919111222333", "pwd": "pwd123password"}
    login_res = await client.post("/api/account/phone/login", json=reg_payload)
    token = login_res.json()["data"]["acv"]
    headers = {"Token": token}

    # 2. Get deposit info
    dep_info_res = await client.post("/api/pay/deposit/info2", headers=headers)
    assert dep_info_res.status_code == 200
    channels = dep_info_res.json()["data"]["channels"]
    assert len(channels) >= 3

    # 3. Create deposit order
    create_scr_res = await client.post(
        "/api/pay/scrNew/createscr",
        headers={**headers, "X-Idempotency-Key": "idemp_test_1"},
        json={"amount": 500, "payChannel": "UPI_PAYTM"}
    )
    assert create_scr_res.status_code == 200
    scr_data = create_scr_res.json()["data"]
    order_id = scr_data["orderId"]
    assert order_id.startswith("ORD")
    assert "upi://pay" in scr_data["payUrl"]

    # 4. Submit UTR reference
    utr_res = await client.post(
        "/api/pay/add/utr",
        headers=headers,
        json={"orderId": order_id, "utr": "432198765432"}
    )
    assert utr_res.status_code == 200
    assert utr_res.json()["status"] == 200

    # 5. Settle deposit via webhook
    webhook_res = await client.post(f"/api/pay/webhook/deposit?order_id={order_id}")
    assert webhook_res.status_code == 200

    # 6. Verify updated balance
    info_res = await client.post("/api/account/info", headers=headers)
    wallet_info = info_res.json()["data"]["info"]
    assert wallet_info["cash"] == 500.00
    assert wallet_info["deposit"] == 500.00
    assert wallet_info["wagerReq"] == 500.00  # 1x turnover requirement

    # 7. Bind bank payout method
    bind_res = await client.post(
        "/api/account/add/withdrawal/payType",
        headers=headers,
        json={
            "type": "BANK",
            "accountHolder": "Test Player",
            "accountNumber": "1234567890",
            "ifsc": "SBIN0001234"
        }
    )
    assert bind_res.status_code == 200
    method_id = bind_res.json()["data"]["id"]

    # 8. Attempt withdrawal while wagering requirement is unfulfilled (wagerReq > 0)
    wth_attempt = await client.post(
        "/api/pay/withdrawal/apply/create",
        headers=headers,
        json={"amount": 250, "payTypeId": method_id}
    )
    assert wth_attempt.json()["status"] == 400
    assert "wagering requirement" in wth_attempt.json()["message"].lower()

    # 9. Satisfy wagering requirement via game play simulation (wager turnover >= 500)
    for _ in range(5):
        await client.post(
            "/api/games/play",
            headers=headers,
            json={"gameId": "jili_cai_shen", "betAmount": 100}
        )

    # 10. Check that wagerReq is now cleared
    info_after_bets = await client.post("/api/account/info", headers=headers)
    assert info_after_bets.json()["data"]["info"]["wagerReq"] == 0.0

    # Ensure cash balance is sufficient for withdrawal
    current_cash = info_after_bets.json()["data"]["info"]["cash"]
    if current_cash < 200:
        # Deposit more to test withdrawal
        topup_res = await client.post("/api/pay/scrNew/createscr", headers=headers, json={"amount": 1000, "payChannel": "UPI_PAYTM"})
        topup_id = topup_res.json()["data"]["orderId"]
        await client.post(f"/api/pay/webhook/deposit?order_id={topup_id}")
        # Clear the additional wager requirement
        for _ in range(10):
            await client.post("/api/games/play", headers=headers, json={"gameId": "jili_cai_shen", "betAmount": 100})

    # 11. Apply withdrawal successfully
    wth_success = await client.post(
        "/api/pay/withdrawal/apply/create",
        headers=headers,
        json={"amount": 200, "payTypeId": method_id}
    )
    assert wth_success.status_code == 200
    assert wth_success.json()["status"] == 200
    wth_order_id = wth_success.json()["data"]["orderId"]

    # 12. Speedup withdrawal
    speedup_res = await client.post("/api/pay/speedup", headers=headers, json={"orderId": wth_order_id})
    assert speedup_res.json()["status"] == 200

    # 13. Cancel withdrawal and restore frozen funds
    cancel_res = await client.post("/api/pay/slow/cancel", headers=headers, json={"orderId": wth_order_id})
    assert cancel_res.json()["status"] == 200
    assert cancel_res.json()["data"]["status"] == "CANCELLED"
