from datetime import datetime, timedelta
from decimal import Decimal

from app.services.exchange_matching import plan_house_fallback, plan_matches


def order(order_id, user_id, side, price, size, at=0, tif="GTC"):
    return {"id": order_id, "user_id": user_id, "side": side,
            "price": Decimal(str(price)), "stake": Decimal(str(size)),
            "matched_stake": Decimal("0"), "unmatched_stake": Decimal(str(size)),
            "status": "OPEN", "time_in_force": tif, "match_id": "m1",
            "market_type": "MATCH_WINNER", "selection": "IND",
            "created_at": datetime(2026, 1, 1) + timedelta(seconds=at)}


def test_taker_back_matches_resting_lay_at_maker_price():
    result = plan_matches(order(2, 2, "BACK", "1.90", "100"),
                          [order(1, 1, "LAY", "1.95", "100")])
    assert result["fills"][0]["price"] == Decimal("1.95")
    assert result["taker"]["status"] == "MATCHED"


def test_taker_lay_matches_resting_back_at_maker_price_and_refunds():
    result = plan_matches(order(2, 2, "LAY", "2.00", "100"),
                          [order(1, 1, "BACK", "1.90", "100")])
    assert result["fills"][0]["price"] == Decimal("1.90")
    assert result["fills"][0]["lay_refund"] == Decimal("10.00")


def test_partial_fill_multiple_resting_orders_and_price_time_priority():
    resting = [order(9, 9, "LAY", "1.95", "40", 2),
               order(8, 8, "LAY", "1.95", "30", 1),
               order(7, 7, "LAY", "1.98", "50", 0)]
    result = plan_matches(order(2, 2, "BACK", "1.90", "100"), resting)
    assert [(f["lay_order_id"], f["matched_stake"]) for f in result["fills"]] == [
        (8, Decimal("30.00")), (9, Decimal("40.00")), (7, Decimal("30.00"))]
    assert result["taker"]["matched_stake"] == Decimal("100.00")
    assert result["taker"]["unmatched_stake"] == Decimal("0.00")


def test_self_match_is_skipped_without_cancelling_resting_order():
    own = order(1, 5, "LAY", "2.00", "100")
    result = plan_matches(order(2, 5, "BACK", "2.00", "100"), [own])
    assert result["fills"] == []
    assert result["self_match_skips"] == 1
    assert result["resting_orders"][0]["status"] == "OPEN"


def test_fok_is_all_or_nothing_and_ioc_cancels_remainder():
    small_rest = [order(1, 1, "LAY", "2.00", "40")]
    fok = plan_matches(order(2, 2, "BACK", "2.00", "100", tif="FOK"), small_rest)
    assert fok["fills"] == []
    assert fok["taker"]["unmatched_stake"] == Decimal("100")
    ioc = plan_matches(order(3, 3, "BACK", "2.00", "100", tif="IOC"), small_rest)
    assert ioc["fills"][0]["matched_stake"] == Decimal("40.00")
    assert ioc["taker"]["unmatched_stake"] == Decimal("0.00")
    assert ioc["cancelled_remainder"] == Decimal("60")


def test_house_disabled_by_default_and_enabled_fill_respects_each_cap():
    taker = order(2, 2, "BACK", "1.50", "100")
    assert plan_house_fallback(taker, 100, "0.50", 0, 0, 0) is None
    args = (taker, 100, "0.50", 0, 0, 0)
    fill = plan_house_fallback(*args, market_cap=80, selection_cap=70,
                               user_cap=60, enabled=True)
    assert fill["counterparty_type"] == "HOUSE"
    assert fill["matched_stake"] == Decimal("60.00")
    assert plan_house_fallback(taker, 100, "0.50", 80, 0, 0,
                               market_cap=80, enabled=True) is None
    assert plan_house_fallback(taker, 100, "0.50", 0, 70, 0,
                               selection_cap=70, enabled=True) is None
    assert plan_house_fallback(taker, 100, "0.50", 0, 0, 60,
                               user_cap=60, enabled=True) is None


def test_no_overfill_across_many_orders():
    taker = order(1000, 1000, "BACK", "2.00", "100")
    resting = [order(i, i, "LAY", "2.00", "100") for i in range(100)]
    fills = plan_matches(taker, resting)["fills"]
    assert sum((f["matched_stake"] for f in fills), Decimal("0")) == Decimal("100.00")
    assert all(f["matched_stake"] <= Decimal("100") for f in fills)
