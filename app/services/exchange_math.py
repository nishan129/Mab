"""Pure Decimal math for the cricket exchange."""
from decimal import Decimal
from typing import Any, Iterable, Mapping

from app.config import settings
from app.services.cricket_exchange import calculate_exact, money, settle

ZERO = Decimal("0.00")


def _decimal(value: Any) -> Decimal:
    """Convert numeric input without passing through binary floating point."""
    result = value if isinstance(value, Decimal) else Decimal(str(value))
    if not result.is_finite():
        raise ValueError("Value must be finite")
    return result


def validate_price_on_ladder(price: Any, tick_size: Any = None) -> bool:
    """Validate a tick; cricket odds 2.00 are valid on a 0.01 ladder."""
    value = _decimal(price)
    tick = _decimal(tick_size if tick_size is not None else settings.EXCHANGE_TICK_SIZE)
    low, high = _decimal(settings.EXCHANGE_MIN_ODDS), _decimal(settings.EXCHANGE_MAX_ODDS)
    if tick <= 0 or value < low or value > high or value % tick != 0:
        raise ValueError("Price is outside the allowed tick ladder")
    return True


def reserve_for_order(side: str, stake: Any, odds: Any) -> Decimal:
    """Return reserve; a cricket BACK of 1000 at 2.00 reserves 1000."""
    return calculate_exact(side, stake, odds)["liability"]


def matched_liability(side: str, matched_stake: Any, price: Any) -> Decimal:
    """Return matched reserve; a cricket LAY of 400 at 1.80 reserves 320."""
    return reserve_for_order(side, matched_stake, price)


def can_match(back_price: Any, lay_price: Any) -> bool:
    """BACK crosses LAY at equality; cricket BACK 1.90 cannot cross LAY 1.80."""
    return _decimal(back_price) <= _decimal(lay_price)


def execution_price(resting_side: str, resting_price: Any, incoming_price: Any) -> Decimal:
    """Use maker price; cricket resting LAY 1.90 executes at 1.90."""
    side = str(resting_side).upper()
    if side not in {"BACK", "LAY"}:
        raise ValueError("Side must be BACK or LAY")
    _decimal(incoming_price)  # Validate input while retaining maker price.
    return _decimal(resting_price)


def match_fill(back_price: Any, lay_price: Any, matched_stake: Any,
               resting_side: str) -> dict[str, Decimal]:
    """Calculate maker fill/refund; 400 LAY at 2.00 matched at 1.80 refunds 80."""
    back, lay, size = _decimal(back_price), _decimal(lay_price), money(_decimal(matched_stake))
    if size <= ZERO or not can_match(back, lay):
        raise ValueError("Positive stake and crossing prices are required")
    side = str(resting_side).upper()
    price = execution_price(side, back if side == "BACK" else lay,
                            lay if side == "BACK" else back)
    lay_refund = money(size * (lay - price)) if price < lay else ZERO
    return {"matched_stake": size, "price": price,
            "back_refund": ZERO, "lay_refund": lay_refund}


def settle_fill(side: str, matched_stake: Any, price: Any,
                selection_won: bool) -> dict[str, Decimal]:
    """Settle cricket BACK 1000 at 2.00: win pays 2000 with 1000 PnL."""
    stake, odds = _decimal(matched_stake), _decimal(price)
    reserve = matched_liability(side, stake, odds)
    pnl, payout = settle(side, stake, odds, reserve, selection_won)
    return {"pnl": pnl, "payout": money(payout), "reserve": reserve}


def commission(net_winnings: Any, rate: Any = None) -> Decimal:
    """Charge positive net only; INR 10.05 winnings at 5 percent costs 0.50."""
    net = _decimal(net_winnings)
    fraction = _decimal(rate if rate is not None else settings.EXCHANGE_COMMISSION_RATE)
    if fraction < 0 or fraction > 1:
        raise ValueError("Commission rate must be between zero and one")
    return money(net * fraction) if net > 0 else ZERO


def net_exposure_by_outcome(orders: Iterable[Mapping[str, Any]]) -> dict[str, Decimal]:
    """Sum PnL by result; cricket BACK 1000 at 2.00 has +1000/-1000 exposure."""
    result: dict[str, Decimal] = {}
    for order in orders:
        selection = str(order["selection"])
        side = str(order["side"]).upper()
        stake, odds = _decimal(order["stake"]), _decimal(order["price"])
        reserve = matched_liability(side, stake, odds)
        outcomes = order.get("outcomes", (selection, "OTHER"))
        for outcome in outcomes:
            won = str(outcome) == selection
            if side == "BACK":
                pnl = money(stake * (odds - 1)) if won else -stake
            elif side == "LAY":
                pnl = -reserve if won else stake
            else:
                raise ValueError("Side must be BACK or LAY")
            key = str(outcome)
            result[key] = result.get(key, ZERO) + pnl
    return {key: money(value) for key, value in result.items()}


def void_amounts(back_stake: Any, lay_stake: Any, price: Any) -> dict[str, Decimal]:
    """Refund exact reserves; cricket BACK 1000 and LAY 400 at 1.80 get 1000/320."""
    return {"back_refund": matched_liability("BACK", back_stake, price),
            "lay_refund": matched_liability("LAY", lay_stake, price)}
