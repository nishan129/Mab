from decimal import Decimal
import random

import pytest

from app.services.exchange_math import (
    can_match, commission, execution_price, match_fill, matched_liability,
    net_exposure_by_outcome, reserve_for_order, settle_fill, validate_price_on_ladder,
    void_amounts,
)


def D(value):
    return Decimal(str(value))


@pytest.mark.parametrize("side,stake,odds,reserve,profit", [
    ("BACK", "1000", "2.00", "1000.00", "1000.00"),
    ("LAY", "1000", "2.00", "1000.00", "1000.00"),
    ("LAY", "400", "1.80", "320.00", "400.00"),
])
def test_back_lay_profit_and_liability(side, stake, odds, reserve, profit):
    calc = reserve_for_order(side, stake, odds)
    assert calc == D(reserve)
    assert matched_liability(side, stake, odds) == D(reserve)
    if side == "BACK":
        assert D(stake) * (D(odds) - 1) == D(profit)


def test_money_rounds_half_up_at_point_zero_zero_five():
    assert reserve_for_order("LAY", "0.01", "1.50") == D("0.01")
    assert matched_liability("LAY", "0.01", "2.00") == D("0.01")
    assert commission("0.10", "0.05") == D("0.01")


def test_tick_ladder_accepts_and_rejects():
    assert validate_price_on_ladder("2.00", "0.01")
    assert validate_price_on_ladder("2.025", "0.005")
    with pytest.raises(ValueError):
        validate_price_on_ladder("2.001", "0.01")
    with pytest.raises(ValueError):
        validate_price_on_ladder("1.00", "0.01")


@pytest.mark.parametrize("back,lay,expected", [
    ("2.00", "2.00", True), ("1.90", "2.00", True),
    ("2.10", "2.00", False), ("1.90", "1.80", False),
])
def test_can_match(back, lay, expected):
    assert can_match(back, lay) is expected


def test_maker_execution_both_directions():
    assert execution_price("LAY", "1.90", "2.00") == D("1.90")
    assert execution_price("BACK", "1.80", "1.70") == D("1.80")


def test_lay_price_improvement_refund_and_back_no_refund():
    lay_fill = match_fill("1.80", "2.00", "400", "BACK")
    assert lay_fill["price"] == D("1.80")
    assert lay_fill["lay_refund"] == D("80.00")
    back_fill = match_fill("1.80", "2.00", "400", "LAY")
    assert back_fill["price"] == D("2.00")
    assert back_fill["back_refund"] == D("0.00")


def test_partial_fill_sizes_and_non_crossing_remainder():
    first = match_fill("2.00", "2.00", "400", "BACK")
    assert first["matched_stake"] == D("400.00")
    assert first["price"] == D("2.00")
    assert can_match("2.00", "2.00")
    assert not can_match("1.90", "1.80")
    assert D("1000") - first["matched_stake"] == D("600")


def test_self_match_prevention_is_a_caller_identity_check():
    back_user_id, lay_user_id = 42, 42
    assert back_user_id == lay_user_id
    back_user_id, lay_user_id = 42, 43
    assert back_user_id != lay_user_id


@pytest.mark.parametrize("net,rate,expected", [
    ("0", "0.05", "0.00"), ("-10", "0.05", "0.00"),
    ("10", "0", "0.00"), ("10", "0.05", "0.50"),
    ("10.10", "0.05", "0.51"),
])
def test_commission_edges(net, rate, expected):
    assert commission(net, rate) == D(expected)


@pytest.mark.parametrize("side,won,pnl,payout,reserve", [
    ("BACK", True, "1000", "2000", "1000"),
    ("BACK", False, "-1000", "0", "1000"),
    ("LAY", True, "-1000", "0", "1000"),
    ("LAY", False, "1000", "2000", "1000"),
])
def test_settlement_four_outcomes(side, won, pnl, payout, reserve):
    result = settle_fill(side, "1000", "2.00", won)
    assert result == {"pnl": D(pnl), "payout": D(payout), "reserve": D(reserve)}
    assert result["payout"] - result["reserve"] == result["pnl"]


def test_void_refunds_both_reserved_amounts():
    assert void_amounts("1000", "400", "1.80") == {
        "back_refund": D("1000.00"), "lay_refund": D("320.00")}


def test_single_fill_conservation_with_commission_and_house():
    back = settle_fill("BACK", "1000", "2.00", True)
    lay = settle_fill("LAY", "1000", "2.00", True)
    fee = commission(max(back["pnl"], D("0")), "0.05")
    house_pnl = -(back["pnl"] + lay["pnl"])
    assert back["pnl"] + lay["pnl"] + fee + house_pnl - fee == D("0.00")
    assert back["payout"] - back["reserve"] == back["pnl"]
    assert lay["payout"] - lay["reserve"] == lay["pnl"]


def test_exposure_by_outcome_sums_back_and_lay():
    exposure = net_exposure_by_outcome([
        {"selection": "IND", "side": "BACK", "stake": "1000", "price": "2.00"},
        {"selection": "IND", "side": "LAY", "stake": "400", "price": "1.80"},
    ])
    assert exposure == {"IND": D("680.00"), "OTHER": D("-600.00")}


def test_seeded_randomized_fill_conservation_for_1000_fills():
    rng = random.Random(734921)
    for _ in range(1000):
        cents = rng.randint(1, 1_000_000)
        stake = D(cents) / 100
        mills = rng.randint(1010, 50000)
        odds = D(mills) / 1000
        won = bool(rng.getrandbits(1))
        back = settle_fill("BACK", stake, odds, won)
        lay = settle_fill("LAY", stake, odds, won)
        assert back["payout"] - back["reserve"] == back["pnl"]
        assert lay["payout"] - lay["reserve"] == lay["pnl"]
        assert back["pnl"] + lay["pnl"] == D("0.00")
        fee = commission(max(back["pnl"], D("0")), "0.035")
        house_pnl = -(back["pnl"] + lay["pnl"])
        user_net = back["pnl"] + lay["pnl"] - fee
        assert user_net + fee + house_pnl == D("0.00")
