from datetime import datetime, timedelta
from uuid import uuid4

import pytest

from app.core.exceptions import AppException
from app.models.betting import Bet
from app.models.cricket import CricketBet, CricketMatch
from app.models.user import User
from app.models.wallet import Wallet, WalletLedger
from app.services.cricket_service import CricketService


@pytest.fixture
def make_cricket_fixture(db_session):
    created = []

    def make(*, live=False, completed=False):
        suffix = uuid4().hex[:12]
        user = User(mobile=f"9{suffix[:9]}", nickname="Market Tester", status="ACTIVE", age_verified=True)
        db_session.add(user)
        db_session.flush()
        wallet = Wallet(user_id=user.id, cash_balance=10000)
        match = CricketMatch(
            id=f"cric_api_{suffix}", external_id=f"provider_{suffix}",
            category="COMPLETED" if completed else "LIVE" if live else "TODAY",
            tournament="Test Series", match_type="T20", stadium="Test Ground",
            stadium_image="", start_time="Test time", status_text="Test status",
            home_code="HOM", home_name="Home", home_logo="",
            away_code="AWY", away_name="Away", away_logo="",
            toss_status="SUSPENDED", match_status="VOID" if completed else "SUSPENDED",
            is_live=live, is_completed=completed,
            scheduled_at=datetime.utcnow() + timedelta(hours=2) if not live and not completed else datetime.utcnow() - timedelta(minutes=5),
        )
        db_session.add_all([wallet, match])
        db_session.commit()
        created.append((user, wallet, match))
        return user, wallet, match

    yield make

    for user, wallet, match in created:
        db_session.query(WalletLedger).filter_by(wallet_id=wallet.id).delete()
        cricket_bets = db_session.query(CricketBet).filter(CricketBet.match_id == match.id).all()
        for bet in cricket_bets:
            if bet.master_bet_id:
                master = db_session.get(Bet, bet.master_bet_id)
                if master:
                    db_session.delete(master)
            db_session.delete(bet)
        db_session.delete(match)
        db_session.delete(wallet)
        db_session.delete(user)
    db_session.commit()


def _place(session, match, user_id, odds, *, market_type="MATCH_WINNER", bet_type="BACK"):
    return CricketService.place_bet(
        session=session,
        user_id=user_id,
        match_id=match.id,
        market_type=market_type,
        selected_team=match.home_code,
        odds=odds,
        bet_amount=100,
        idempotency_key=uuid4().hex,
        bet_type=bet_type,
    )


@pytest.mark.parametrize("outcome", ["win", "void", "loss"])
def test_cricket_ledger_per_bucket_on_stake_and_settlement(make_cricket_fixture, db_session, outcome):
    user, wallet, match = make_cricket_fixture()
    wallet.cash_balance, wallet.bonus_balance = 60, 40
    db_session.commit()
    market = CricketService.get_match_by_id(db_session, match.id)["markets"]["matchWinner"]
    key = uuid4().hex
    args = (db_session, user.id, match.id, "MATCH_WINNER", match.home_code,
            market["exchangeQuotes"]["home"]["back"], 100, key)
    result = CricketService.place_bet(*args)
    assert CricketService.place_bet(*args)["betId"] == result["betId"]
    winner = match.home_code if outcome == "win" else match.away_code
    def settle():
        return CricketService._settle_market(db_session, match, "MATCH_WINNER", winner, void=outcome == "void")

    assert len(settle()) == 1
    assert settle() == []
    db_session.commit()
    assert settle() == []
    rows = db_session.query(WalletLedger).filter_by(wallet_id=wallet.id).order_by(WalletLedger.id).all()
    expected = [("BET_DEBIT", "cash_balance", -60), ("BET_DEBIT", "bonus_balance", -40)]
    if outcome == "void":
        expected += [("BET_REFUND", "cash_balance", 60), ("BET_REFUND", "bonus_balance", 40)]
    elif outcome == "win":
        payout = db_session.get(CricketBet, result["betId"]).win_amount
        assert payout > 100
        expected.append(("BET_PAYOUT", "cash_balance", payout))
    assert [(r.entry_type, r.field, r.amount) for r in rows] == expected
    assert all(r.idempotency_key and r.reference_type == "CRICKET_BET"
               and r.reference_id == str(result["betId"]) for r in rows)
    assert wallet.cash_balance + wallet.bonus_balance == 100 + sum(r.amount for r in rows)


@pytest.mark.parametrize("bet_type", ["BACK", "LAY"])
def test_upcoming_model_market_is_open_and_confirmation_accepts_displayed_price(make_cricket_fixture, db_session, bet_type):
    user, _, match = make_cricket_fixture()
    provider_updated_at = match.updated_at
    displayed = CricketService.get_match_by_id(db_session, match.id)
    market = displayed["markets"]["matchWinner"]

    assert market["status"] == "OPEN"
    assert market["orderPlacementEnabled"] is True
    assert market["exchangeEnabled"] is True  # Legacy response field remains compatible.
    assert market["priceSource"] == "model"
    assert db_session.get(CricketMatch, match.id).match_status == "OPEN"
    assert db_session.get(CricketMatch, match.id).updated_at == provider_updated_at

    shown_price = market["exchangeQuotes"]["home"][bet_type.casefold()]
    result = _place(db_session, match, user.id, shown_price, bet_type=bet_type)
    assert result["status"] == "PENDING"


def test_toss_market_is_unavailable_in_response_and_rejected_on_confirm(make_cricket_fixture, db_session):
    user, _, match = make_cricket_fixture()
    displayed = CricketService.get_match_by_id(db_session, match.id)
    market = displayed["markets"]["tossWinner"]

    assert market["status"] == "SUSPENDED"
    assert market["orderPlacementEnabled"] is False
    assert market["availabilityReason"] == "ODDS_NOT_SUPPLIED"

    with pytest.raises(AppException) as caught:
        _place(db_session, match, user.id, 2.0, market_type="TOSS_WINNER")
    assert caught.value.message_code == "ERR_CRICKET_ODDS_NOT_SUPPLIED"


@pytest.mark.parametrize("market_type", ["MATCH_WINNER", "TOSS_WINNER"])
def test_live_match_is_suspended_and_rejected_for_every_market(make_cricket_fixture, db_session, market_type):
    user, _, match = make_cricket_fixture(live=True)
    displayed = CricketService.get_match_by_id(db_session, match.id)
    market = displayed["markets"]["matchWinner" if market_type == "MATCH_WINNER" else "tossWinner"]

    assert market["status"] == "SUSPENDED"
    assert market["orderPlacementEnabled"] is False
    assert market["availabilityReason"] == "MATCH_LIVE"

    with pytest.raises(AppException) as caught:
        _place(db_session, match, user.id, 2.0, market_type=market_type)
    assert caught.value.message_code == "ERR_CRICKET_MATCH_LIVE"


def test_match_that_starts_after_display_is_rejected(make_cricket_fixture, db_session):
    user, _, match = make_cricket_fixture()
    displayed = CricketService.get_match_by_id(db_session, match.id)
    shown_odds = displayed["markets"]["matchWinner"]["exchangeQuotes"]["home"]["back"]

    match.is_live = True
    match.category = "LIVE"
    match.match_status = "SUSPENDED"
    db_session.commit()
    with pytest.raises(AppException) as caught:
        _place(db_session, match, user.id, shown_odds)
    assert caught.value.message_code == "ERR_CRICKET_MATCH_LIVE"


@pytest.mark.parametrize("invalid_price", ["invalid_probability", "missing_price"])
def test_invalid_model_price_is_unavailable_and_rejected(make_cricket_fixture, db_session, monkeypatch, invalid_price):
    user, _, match = make_cricket_fixture()
    if invalid_price == "invalid_probability":
        monkeypatch.setattr(
            "app.services.cricket_service.predict_match",
            lambda history, target, ratings=None: {"probabilities": {"HOM": 0.0, "AWY": 1.0}},
        )
    else:
        monkeypatch.setattr(
            "app.services.cricket_service.exchange_prices",
            lambda probability: {"back": None, "lay": None, "fair": None},
        )

    displayed = CricketService.get_match_by_id(db_session, match.id)
    market = displayed["markets"]["matchWinner"]
    assert market["status"] == "SUSPENDED"
    assert market["orderPlacementEnabled"] is False
    assert market["availabilityReason"] == "ODDS_UNAVAILABLE"

    with pytest.raises(AppException) as caught:
        _place(db_session, match, user.id, 2.0)
    assert caught.value.message_code == "ERR_CRICKET_ODDS_UNAVAILABLE"


def test_stale_submitted_model_price_gets_specific_price_changed_error(make_cricket_fixture, db_session):
    user, _, match = make_cricket_fixture()
    displayed = CricketService.get_match_by_id(db_session, match.id)
    shown_odds = displayed["markets"]["matchWinner"]["exchangeQuotes"]["home"]["back"]

    with pytest.raises(AppException) as caught:
        _place(db_session, match, user.id, shown_odds + 0.01)
    assert caught.value.message_code == "ERR_CRICKET_PRICE_CHANGED"
    assert "price changed" in caught.value.message.lower()


def test_completed_match_is_rejected_as_closed(make_cricket_fixture, db_session):
    user, _, match = make_cricket_fixture(completed=True)
    displayed = CricketService.get_match_by_id(db_session, match.id)
    market = displayed["markets"]["matchWinner"]
    assert market["status"] in {"VOID", "SETTLED"}
    assert market["orderPlacementEnabled"] is False

    with pytest.raises(AppException) as caught:
        _place(db_session, match, user.id, 2.0)
    assert caught.value.message_code == "ERR_CRICKET_MARKET_CLOSED"
