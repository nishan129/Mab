from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.services.lottery_service import LotteryService
from app.models.wallet import WalletLedger
from app.services.wallet_ledger_service import WalletLedgerService


def test_lottery_bets_apply_deposit_turnover(client, db_session, admin_login_payload, admin_verification, firebase_signup, signup_password):
    # Register a player and deposit funds.
    client.post("/api/account/register", json=firebase_signup({"phone": "919111222333", "pwd": signup_password, "age": 22}))
    login_res = client.post("/api/account/phone/login", json={"phone": "919111222333", "pwd": signup_password})
    token = login_res.json()["data"]["acv"]
    headers = {"Token": token}

    dep_info_res = client.post("/api/pay/deposit/info2", headers=headers)
    assert dep_info_res.status_code == 200
    assert len(dep_info_res.json()["data"]["channels"]) >= 3

    create_scr_res = client.post(
        "/api/pay/scrNew/createscr",
        headers={**headers, "X-Idempotency-Key": "idemp_test_1"},
        json={"amount": 500, "payChannel": "UPI_PAYTM"},
    )
    assert create_scr_res.status_code == 200
    scr_data = create_scr_res.json()["data"]
    order_id = scr_data["orderId"]
    assert order_id.startswith("ORD")

    utr_res = client.post("/api/pay/add/utr", headers=headers, json={"orderId": order_id, "utr": "432198765432"})
    assert utr_res.status_code == 200
    assert utr_res.json()["status"] == 200
    admin_login = client.post("/api/account/phone/login", json=admin_login_payload)
    admin_headers = {"Token": admin_login.json()["data"]["acv"]}
    approval = client.post(
        "/api/admin/deposits/verify-utr",
        headers=admin_headers,
        json={"adminVerification": admin_verification, "orderId": order_id, "approved": True, "verifiedUtr": "432198765432", "verifiedAmount": 500},
    )
    assert approval.json()["data"]["status"] == "APPROVED"

    # Cookie authentication is per browser session; return to the player account.
    client.post("/api/account/phone/login", json={"phone": "919111222333", "pwd": signup_password})

    info_res = client.post("/api/account/info", headers=headers)
    wallet_info = info_res.json()["data"]["info"]
    assert wallet_info["cash"] == 500.00
    assert wallet_info["deposit"] == 500.00
    assert wallet_info["wagerReq"] == 500.00

    # Use real WinGo bets, covering red and green so the settled round pays at
    # least one winning selection while all ₹500 of turnover is recorded.
    now = datetime.now(timezone.utc)
    # Use a controlled round so the real scheduler cannot seal it at a minute boundary.
    period = LotteryService._new_period(db_session, "wingo_1min", int(now.timestamp()))
    period.start_time = now.replace(tzinfo=None) - timedelta(minutes=1)
    period.end_time = now.replace(tzinfo=None) + timedelta(minutes=2)
    db_session.commit()
    issue_number = period.issue_number
    for color in ("RED", "GREEN"):
        bet_res = client.post(
            "/api/v1/lottery/bet",
            headers={**headers, "X-Idempotency-Key": f"turnover-{color.lower()}-test"},
            json={"gameType": "wingo_1min", "issueNumber": issue_number, "betType": "COLOR", "betSelect": color, "amount": 250, "multiple": 1},
        )
        assert bet_res.status_code == 200
        assert bet_res.json()["status"] == 200

    period.end_time = datetime.utcnow() - timedelta(seconds=1)
    db_session.commit()
    LotteryService._settle_period(db_session, period)

    info_after_bets = client.post("/api/account/info", headers=headers).json()["data"]["info"]
    assert info_after_bets["wagerReq"] == 0.0
    assert info_after_bets["cash"] >= 200.0
    ledger_entries = db_session.execute(select(WalletLedger).where(WalletLedger.user_id == login_res.json()["data"]["userId"])).scalars().all()
    assert "DEPOSIT" in {entry.entry_type for entry in ledger_entries}
    assert "BET_DEBIT" in {entry.entry_type for entry in ledger_entries}
    player_wallet = db_session.execute(select(WalletLedger.wallet_id).where(WalletLedger.user_id == login_res.json()["data"]["userId"])).scalars().first()
    assert WalletLedgerService.reconcile(db_session, player_wallet)[0]["mismatches"] == {}
