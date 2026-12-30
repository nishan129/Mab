from app.config import settings


def test_fantasy_cricket_lobby_and_contests(client, db_session, monkeypatch, firebase_signup, signup_password):
    # 1. Fetch public cricket lobby
    lobby_res = client.get("/api/merchant/v3/lobby/public?currencyCode=INR")
    assert lobby_res.status_code == 200
    etag = lobby_res.headers.get("ETag")
    assert etag is not None
    data = lobby_res.json()
    assert len(data["data"]) >= 1
    match_card = data["data"][0]
    assert match_card["match"]["matchId"] == "cricket_ind_aus_2026"
    assert match_card["mega"]["entryFee"]["amount"] == "5"

    # 2. Test Conditional Request with If-None-Match returning HTTP 304
    cached_res = client.get(
        "/api/merchant/v3/lobby/public?currencyCode=INR",
        headers={"If-None-Match": etag}
    )
    assert cached_res.status_code == 304

    # 3. Join contest with a user
    client.post("/api/account/register", json=firebase_signup({"phone": "919333444555", "pwd": signup_password, "age": 22}))
    reg_res = client.post("/api/account/phone/login", json={"phone": "919333444555", "pwd": signup_password})
    token = reg_res.json()["data"]["acv"]
    from sqlalchemy import select
    from app.models.user import User
    from app.models.wallet import Wallet
    player = db_session.execute(select(User).where(User.mobile == "919333444555")).scalars().one()
    db_session.execute(select(Wallet).where(Wallet.user_id == player.id)).scalars().one().cash_balance = 100
    db_session.commit()
    headers = {"Token": token}

    join_res = client.post(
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
    monkeypatch.setattr(settings, "FANTASY_FREE_PASS_ENABLED", True)
    spin_res = client.post("/api/og/game/dream11/free-pass/spin", headers=headers)
    assert spin_res.status_code == 200
    assert spin_res.json()["status"] == 200
    assert spin_res.json()["data"]["prize"] is not None
