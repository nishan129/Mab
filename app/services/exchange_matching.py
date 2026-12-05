"""Pure planning for exchange fills. This module performs no persistence or wallet writes."""
from copy import deepcopy
from decimal import Decimal
from typing import Any, Iterable, Mapping

from app.config import settings
from app.services.cricket_exchange import prices
from app.services.exchange_math import can_match, match_fill

ZERO = Decimal("0.00")


def _d(value: Any) -> Decimal:
    value = value if isinstance(value, Decimal) else Decimal(str(value))
    if not value.is_finite():
        raise ValueError("Order numbers must be finite")
    return value


def _time(order: Mapping[str, Any]):
    return order["created_at"]


def _priority(order: Mapping[str, Any], resting_side: str):
    price = _d(order["price"])
    return ((-price if resting_side == "BACK" else price), _time(order), order["id"])


def plan_matches(taker: Mapping[str, Any], resting_orders: Iterable[Mapping[str, Any]]) -> dict:
    """Plan price-time fills; a 1000 BACK can consume 400 then 600 from two LAY orders."""
    incoming = deepcopy(dict(taker))
    side = str(incoming["side"]).upper()
    if side not in {"BACK", "LAY"}:
        raise ValueError("Side must be BACK or LAY")
    tif = str(incoming.get("time_in_force", "GTC")).upper()
    if tif not in {"GTC", "IOC", "FOK"}:
        raise ValueError("Unsupported time in force")
    remaining = _d(incoming.get("unmatched_stake", incoming["stake"]))
    if remaining < ZERO:
        raise ValueError("Unmatched stake cannot be negative")
    opposite = "LAY" if side == "BACK" else "BACK"
    candidates = [deepcopy(dict(order)) for order in resting_orders
                  if str(order.get("side", "")).upper() == opposite
                  and order.get("status", "OPEN") in {"OPEN", "PARTIALLY_MATCHED"}
                  and str(order.get("match_id")) == str(incoming.get("match_id"))
                  and str(order.get("market_type")) == str(incoming.get("market_type"))
                  and str(order.get("selection")) == str(incoming.get("selection"))]
    candidates.sort(key=lambda order: _priority(order, opposite))
    fills = []
    eligible = []
    for order in candidates:
        bp, lp = (_d(incoming["price"]), _d(order["price"])) if side == "BACK" else (_d(order["price"]), _d(incoming["price"]))
        if not can_match(bp, lp):
            continue
        eligible.append(order)
        if order.get("user_id") == incoming.get("user_id"):
            continue
        available = _d(order.get("unmatched_stake", order["stake"]))
        size = min(remaining, available)
        if size <= ZERO:
            continue
        matched = match_fill(bp, lp, size, opposite)
        fill = {"back_order_id": incoming.get("id") if side == "BACK" else order.get("id"),
                "lay_order_id": order.get("id") if side == "BACK" else incoming.get("id"),
                "back_user_id": incoming.get("user_id") if side == "BACK" else order.get("user_id"),
                "lay_user_id": order.get("user_id") if side == "BACK" else incoming.get("user_id"),
                "counterparty_type": "USER", **matched}
        fills.append(fill)
        remaining -= size
        order["matched_stake"] = _d(order.get("matched_stake", ZERO)) + size
        order["unmatched_stake"] = available - size
        order["status"] = "MATCHED" if order["unmatched_stake"] == ZERO else "PARTIALLY_MATCHED"
        fill["resting_order_state"] = order
        if remaining == ZERO:
            break

    requested = _d(incoming.get("unmatched_stake", incoming["stake"]))
    if tif == "FOK" and remaining > ZERO:
        return {"fills": [], "taker": dict(taker), "resting_orders": list(resting_orders),
                "cancelled_remainder": ZERO, "self_match_skips": sum(o.get("user_id") == incoming.get("user_id") for o in eligible)}
    old_matched = _d(incoming.get("matched_stake", ZERO))
    incoming["matched_stake"] = old_matched + (requested - remaining)
    incoming["unmatched_stake"] = remaining
    if remaining == ZERO:
        incoming["status"] = "MATCHED"
    elif incoming["matched_stake"] > ZERO:
        incoming["status"] = "PARTIALLY_MATCHED" if tif == "GTC" else "CANCELLED"
    else:
        incoming["status"] = "CANCELLED" if tif == "IOC" else incoming.get("status", "OPEN")
    cancelled = remaining if tif == "IOC" else ZERO
    if tif == "IOC":
        incoming["unmatched_stake"] = ZERO
    return {"fills": fills, "taker": incoming, "resting_orders": candidates,
            "cancelled_remainder": cancelled,
            "self_match_skips": sum(o.get("user_id") == incoming.get("user_id") for o in eligible)}


def plan_house_fallback(taker: Mapping[str, Any], remaining: Any, probability: Any,
                        market_exposure: Any, selection_exposure: Any,
                        user_exposure: Any, market_cap: Any = None,
                        selection_cap: Any = None, user_cap: Any = None,
                        enabled: bool | None = None) -> dict | None:
    """Offer capped model liquidity only after book matching; disabled by default."""
    if enabled is None:
        enabled = settings.EXCHANGE_HOUSE_LIQUIDITY_ENABLED
    if not enabled:
        return None
    side = str(taker["side"]).upper()
    quote = prices(float(probability))
    house_side = "LAY" if side == "BACK" else "BACK"
    price = Decimal(str(quote["back"] if house_side == "LAY" else quote["lay"]))
    user_limit = _d(user_cap if user_cap is not None else settings.EXCHANGE_MAX_USER_MARKET_EXPOSURE)
    sel_limit = _d(selection_cap if selection_cap is not None else settings.EXCHANGE_HOUSE_MARKET_EXPOSURE_CAP)
    mkt_limit = _d(market_cap if market_cap is not None else settings.EXCHANGE_HOUSE_MARKET_EXPOSURE_CAP)
    available = min(_d(remaining), max(ZERO, user_limit - _d(user_exposure)),
                    max(ZERO, sel_limit - _d(selection_exposure)),
                    max(ZERO, mkt_limit - _d(market_exposure)))
    back_price = _d(taker["price"]) if side == "BACK" else price
    lay_price = price if side == "BACK" else _d(taker["price"])
    if available <= ZERO or not can_match(back_price, lay_price):
        return None
    fill = match_fill(back_price, lay_price, available, house_side)
    return {"back_order_id": taker.get("id") if side == "BACK" else None,
            "lay_order_id": taker.get("id") if side == "LAY" else None,
            "back_user_id": taker.get("user_id") if side == "BACK" else None,
            "lay_user_id": taker.get("user_id") if side == "LAY" else None,
            "counterparty_type": "HOUSE", "house_side": house_side, **fill}
