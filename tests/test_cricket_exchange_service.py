"""Real PostgreSQL cash, locking, lifecycle and HTTP tests for house-backed cricket."""

from concurrent.futures import ThreadPoolExecutor
import json
from datetime import timedelta
from decimal import Decimal as D
from threading import Barrier

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.core.exceptions import BadRequestException
from app.models.cricket import CricketMatch
from app.models.cricket_exchange import Market, MarketEvent, Wager
from app.models.user import User
from app.models.wallet import Wallet, WalletLedger
from app.services import cricket_exchange_service as ex
from app.services.cricket_service import CricketService
from app.services.wallet_ledger_service import WalletLedgerService


@pytest.fixture
def game(db_session, monkeypatch):
    for name, value in {
        "EXCHANGE_MIN_STAKE": "1.00",
        "EXCHANGE_BETTING_ENABLED": True,
        "QUOTE_TTL_SECONDS": 120,
        "CRICKET_TOSS_ODDS": {"A": (D("1.77"), D("1.77")), "B": (D("1.77"), D("1.77"))},
        "CRICKET_MATCH_ODDS": {"A": (D("1.77"), D("1.77")), "B": (D("1.77"), D("1.77"))},
    }.items():
        monkeypatch.setattr(settings, name, value)
    Session = sessionmaker(db_session.bind)
    with Session.begin() as db:
        user = User(nickname="Player", age_verified=True)
        db.add(user)
        db.flush()
        uid = user.id
        wallet = Wallet(user_id=uid)
        db.add(wallet)
        db.flush()
        WalletLedgerService.credit(db, wallet.id, "cash_balance", D("200"), "OPENING_BALANCE", "opening")
        for match, live in [("fixture", False), ("live", True)]:
            db.add(
                CricketMatch(
                    **CricketService._map_provider_match(
                        {
                            "id": match,
                            "teams": ["A", "B"],
                            "matchStarted": live,
                            "matchEnded": False,
                            "dateTimeGMT": (ex.now() + timedelta(hours=-1 if live else 1)).isoformat(),
                        }
                    )
                )
            )
    with Session.begin() as db:
        markets = [*ex.ensure_markets(db, "cric_api_fixture"), *ex.ensure_markets(db, "cric_api_live")]
    return Session, uid, [m for m in markets if m["status"] == "OPEN"]


def place(db, uid, m, side="BACK", stake="33.33", key="unique", team=0, odds="1.77"):
    return ex.place_bet(db, uid, m["id"], m["selections"][team]["id"], side, stake, odds, key)


def check(db, uid, cash, types):
    wallet = db.scalar(select(Wallet).where(Wallet.user_id == uid))
    rows = db.scalars(select(WalletLedger).where(WalletLedger.wallet_id == wallet.id)).all()
    assert wallet.cash_balance == sum(row.amount for row in rows) == D(cash)
    assert sorted(row.entry_type for row in rows if row.reference_type == "CRICKET_BET") == sorted(types)


@pytest.mark.parametrize("index", [0, 1], ids=["toss", "match"])
def test_payout_both_sides_and_replay(game, index):
    Session, uid, markets = game
    m = markets[index]
    with Session.begin() as db:
        for side in ("BACK", "LAY"):
            for team in (0, 1):
                bet = place(db, uid, m, side, key=f"{side}{team}", team=team)
                assert D(bet["liability"]) == D("33.33" if side == "BACK" else "25.66")
                assert D(bet["potentialPayout"]) == D("58.99")
        assert place(db, uid, m, "BACK", key="BACK0")["id"] == place(db, uid, m, "BACK", key="BACK0")["id"]
    with pytest.raises(BadRequestException, match="different bet"), Session.begin() as db:
        place(db, uid, m, "LAY", key="BACK0")
    with Session.begin() as db:
        winner = m["selections"][0]["id"]
        assert ex.settle_market(db, m["id"], winner, uid) == dict(
            betsSettled=4, totalPaid="117.98", totalLost="58.99"
        )
        assert ex.settle_market(db, m["id"], winner, uid)["betsSettled"] == 0
        check(db, uid, "200", ["BET_DEBIT"] * 4 + ["BET_PAYOUT"] * 2)
    for operation in [
        lambda db: ex.void_market(db, m["id"], "late", uid),
        lambda db: ex.settle_market(db, m["id"], m["selections"][1]["id"], uid),
        lambda db: place(db, uid, m, key="late"),
    ]:
        with pytest.raises(BadRequestException), Session.begin() as db:
            operation(db)


def test_void_and_user_errors(game):
    Session, uid, (m, _) = game
    for side, stake, odds, code in [
        ("BACK", "201", "1.77", "INSUFFICIENT_BALANCE"),
        ("LAY", "261", "1.77", "INSUFFICIENT_BALANCE"),
        ("LAY", "1.001", "1.77", "INVALID_AMOUNT"),
        ("BACK", "1", "1.75", "PRICE_CHANGED"),
    ]:
        with pytest.raises(BadRequestException) as error, Session.begin() as db:
            place(db, uid, m, side, stake, odds=odds)
        assert error.value.message_code == code
        if code == "PRICE_CHANGED":
            assert error.value.data["back"] == "1.77"
    with Session.begin() as db:
        place(db, uid, m, "LAY", "250")  # nominal stake exceeds balance, liability fits
        place(db, uid, m, "BACK", "5", key="b")
        check(db, uid, "2.50", ["BET_DEBIT"] * 2)
        assert ex.void_market(db, m["id"], "Rain", uid)["totalPaid"] == "197.50"
        assert ex.void_market(db, m["id"], "Rain", uid)["betsSettled"] == 0
        check(db, uid, "200", ["BET_DEBIT", "BET_REFUND"] * 2)
    for operation in [
        lambda db: place(db, uid, m, key="late"),
        lambda db: ex.settle_market(db, m["id"], 1, uid),
    ]:
        with pytest.raises(BadRequestException), Session.begin() as db:
            operation(db)


def test_stale_price_closed_and_suspended(game, monkeypatch):
    Session, uid, (m, _) = game
    original = ex.now()
    monkeypatch.setattr(ex, "now", lambda: original + timedelta(minutes=3))
    with pytest.raises(BadRequestException) as e, Session.begin() as db:
        place(db, uid, m)
    assert e.value.message_code == "PRICE_CHANGED"
    for status in ("OPEN", "SUSPENDED"):
        with Session.begin() as db:
            market = db.get(Market, m["id"])
            market.status = status
            market.closes_at = original + timedelta(minutes=0 if status == "OPEN" else 10)
        with pytest.raises(BadRequestException) as e, Session.begin() as db:
            place(db, uid, m)
        assert e.value.message_code == "MARKET_CLOSED"
    with Session.begin() as db:
        check(db, uid, "200", [])


def test_simultaneous_bets_and_settlers(game):
    Session, uid, (m, _) = game
    barrier = Barrier(20)

    def worker(i):
        barrier.wait(10)
        try:
            with Session.begin() as db:
                return place(db, uid, m, stake="50", key=f"p{i}")["id"]
        except BadRequestException as exc:
            assert exc.message_code == "INSUFFICIENT_BALANCE"

    with ThreadPoolExecutor(max_workers=20) as pool:
        assert len(set(x for x in pool.map(worker, range(20)) if x)) == 4
    with Session.begin() as db:
        check(db, uid, "0", ["BET_DEBIT"] * 4)
    gate = Barrier(2)

    def finish(_):
        gate.wait(10)
        with Session.begin() as db:
            return ex.settle_market(db, m["id"], m["selections"][0]["id"], uid)["betsSettled"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(finish, range(2))) == [0, 4]
    with Session.begin() as db:
        check(db, uid, "354", ["BET_DEBIT", "BET_PAYOUT"] * 4)


def test_limits_commission_and_domain_rollback(game, monkeypatch):
    Session, uid, (m, _) = game
    for setting in ("EXCHANGE_MAX_USER_MARKET_EXPOSURE", "EXCHANGE_HOUSE_MARKET_EXPOSURE_CAP"):
        with monkeypatch.context() as p:
            p.setattr(settings, setting, "10")
            with pytest.raises(BadRequestException) as e, Session.begin() as db:
                place(db, uid, m)
            assert e.value.message_code == "EXPOSURE_LIMIT"
    with pytest.raises(RuntimeError), Session.begin() as db:
        place(db, uid, m)
        raise RuntimeError("domain transaction aborted")
    with Session.begin() as db:
        assert db.scalar(select(func.count(Wager.id))) == 0
        check(db, uid, "200", [])
        place(db, uid, m)
        monkeypatch.setattr(settings, "EXCHANGE_COMMISSION_RATE", "0.10")
        ex.settle_market(db, m["id"], m["selections"][0]["id"], uid)
        check(db, uid, "223.09", ["BET_DEBIT", "BET_PAYOUT", "EXCHANGE_COMMISSION"])


def test_http_permissions_history_demo_and_flag(game, client, monkeypatch):
    from app.core.security import create_access_token

    Session, uid, (market, _) = game
    route = "/api/cricket"
    player = {"Authorization": "Bearer " + create_access_token(uid)}
    with Session.begin() as db:
        admin = db.scalar(select(User.id).where(User.role == "ADMIN"))
    privileged = {"Authorization": "Bearer " + create_access_token(admin, role="ADMIN")}
    request = dict(
        marketId=market["id"],
        selectionId=market["selections"][0]["id"],
        side="LAY",
        stake="33.33",
        odds="1.77",
    )
    assert client.get(route + "/matches/cric_api_fixture/markets").json()["status"] == 200
    missing = client.post(route + "/bets", json=request, headers=player)
    assert missing.json()["status"] != 200
    placed = client.post(
        route + "/bets", json=request, headers={**player, "Idempotency-Key": "http1"}
    ).json()
    assert placed["status"] == 200, placed
    precise = client.post(route + "/bets", content=json.dumps(request).replace('"33.33"', "33.330000000000000001"),
                          headers={**player, "Content-Type":"application/json", "Idempotency-Key":"precision"})
    assert precise.json()["messageCode"] == "INVALID_AMOUNT"
    assert client.get(route + "/bets/my", headers=player).json()["data"]["bets"] == [placed["data"]]
    assert client.get(route + "/bets/my", headers=privileged).json()["data"]["bets"] == []
    url = f"{route}/markets/{market['id']}/void"
    assert client.post(url, json={"reason": "rain"}, headers=player).json()["status"] == 403
    assert (
        client.post(url, json={"reason": "rain"}, headers=privileged).json()["data"]["totalPaid"] == "25.66"
    )
    assert (
        client.post(route + "/bets", json=request, headers={**player, "Idempotency-Key": "http1"}).json()
        == placed
    )
    monkeypatch.setattr(settings, "EXCHANGE_BETTING_ENABLED", False)
    assert client.get(route + "/matches/cric_api_fixture/markets").status_code == 404
    demo = client.get(route + "/demo/match").json()["data"]
    assert demo["isDemoSimulation"] and set(demo["markets"]) == {"tossWinner", "matchWinner"}


def test_parallel_same_key(game):
    Session, uid, (m, _) = game
    gate = Barrier(8)

    def repeat(_):
        gate.wait(10)
        with Session.begin() as db:
            return place(db, uid, m)

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(repeat, range(8)))
    assert all(result == results[0] for result in results)
    with Session.begin() as db:
        check(db, uid, "166.67", ["BET_DEBIT"])
        assert db.scalar(select(func.count(Wager.id))) == 1


def test_deadline_sweep_updates_without_quotes_and_audits_once(game, monkeypatch):
    Session, uid, markets = game
    later = ex.now() + timedelta(hours=2)
    monkeypatch.setattr(ex, "now", lambda: later)
    with Session.begin() as db:
        ex.suspend_closed_markets(db)
    with Session.begin() as db:
        ex.suspend_closed_markets(db)
        for m in markets:
            assert db.get(Market, m["id"]).status == "SUSPENDED"
            events = db.scalars(
                select(MarketEvent).where(MarketEvent.market_id == m["id"], MarketEvent.actor == "worker")
            ).all()
            assert [event.payload["status"] for event in events] == ["SUSPENDED"]
        check(db, uid, "200", [])


def test_parallel_market_creation_and_demo_price_adapter(game):
    from app.services.cricket_demo_service import DEMO_MATCH_ID

    Session, uid, _ = game
    barrier = Barrier(6)

    def read_demo(_):
        barrier.wait(10)
        with Session.begin() as db:
            return ex.ensure_markets(db, DEMO_MATCH_ID)

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(read_demo, range(6)))
    for market_index, expected in enumerate(["OPEN", "SUSPENDED"]):
        assert {result[market_index]["status"] for result in results} == {expected}
        assert len({result[market_index]["id"] for result in results}) == 1
    with Session.begin() as db:
        m = results[0][0]
        assert len(m["selections"]) == 2
        assert D(m["selections"][0]["quote"]["lay"]) >= D(m["selections"][0]["quote"]["back"])
        check(db, uid, "200", [])


def test_uuid_ledger_reference_uniqueness_across_fields(game):
    Session, uid, (market, _) = game
    with Session.begin() as db:
        wager = place(db, uid, market)
        wallet = db.scalar(select(Wallet).where(Wallet.user_id == uid))
        WalletLedgerService.credit(db, wallet.id, "bonus_balance", D("10"), "OPENING_BALANCE", "seed-bonus")
        wallet_id = wallet.id
    with pytest.raises(BadRequestException), Session.begin() as db:
        WalletLedgerService.debit(db, wallet_id, "bonus_balance", D("1"), "BET_DEBIT", "different-key",
                                 "CRICKET_BET", wager["id"])
    with Session.begin() as db:
        assert db.get(Wallet, wallet_id).bonus_balance == D("10")
        assert db.scalar(select(func.count(WalletLedger.id)).where(
            WalletLedger.reference_type=="CRICKET_BET", WalletLedger.reference_id==wager["id"])) == 1


def test_combined_back_and_lay_exposure_for_same_outcome(game, monkeypatch):
    Session, uid, (market, _) = game
    monkeypatch.setattr(settings, "EXCHANGE_HOUSE_MARKET_EXPOSURE_CAP", "50.00")
    with Session.begin() as db:
        place(db, uid, market, side="BACK", team=0, key="back")
    with pytest.raises(BadRequestException) as error, Session.begin() as db:
        place(db, uid, market, side="LAY", team=1, key="lay")
    assert error.value.message_code == "EXPOSURE_LIMIT"
    with Session.begin() as db:
        check(db, uid, "166.67", ["BET_DEBIT"])
