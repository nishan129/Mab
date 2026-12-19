"""House-backed cricket exchange. Caller owns one PostgreSQL transaction per command.

All writers lock the market first. Finalization locks participating wallets in user
order before touching money. Locks remain held until the caller commits.
"""

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import NamedTuple, Protocol
from uuid import uuid4

from sqlalchemy import and_, func, or_, select, tuple_
from sqlalchemy.dialects.postgresql import insert

from app.config import settings
from app.core.compliance_guard import ComplianceGuard
from app.core.exceptions import BadRequestException
from app.models.cricket import CricketMatch, CricketDemoMatchState
from app.models.cricket_exchange import Market, MarketEvent, Selection, Wager
from app.models.user import User
from app.models.wallet import Wallet
from app.services.cricket_demo_service import DEMO_MATCH_ID, _initial_state, _match_view
from app.services.wallet_ledger_service import WalletLedgerService as Ledger


def now():
    return datetime.now(timezone.utc)


def q2(value):
    return value.quantize(Decimal(".01"), rounding=ROUND_HALF_UP)


def decimal_input(value):
    try:
        if isinstance(value, float):
            raise ValueError()
        n = Decimal(value)
        if not n.is_finite() or abs(n) >= 10**16 or n.as_tuple().exponent < -2:
            raise ValueError()
        return q2(n)
    except (ValueError, TypeError, InvalidOperation):
        raise BadRequestException(
            "Use a finite amount with at most two decimal places.", "INVALID_AMOUNT"
        ) from None


def fail(code, message, data=None):
    raise BadRequestException(message, code, data)


def audit(db, market, kind, actor, **payload):
    db.add(
        MarketEvent(
            market_id=market.id, event_type=kind, actor=str(actor), payload=payload, created_at=now()
        )
    )


def locked(db, model, key):
    row = db.scalar(
        select(model).where(model.id == key).with_for_update().execution_options(populate_existing=True)
    )
    if row is None:
        fail("NOT_FOUND", "Requested record was not found.")
    return row


def transition(db, market, status, actor):
    if market.status == status:
        return
    if market.status in ("SETTLED", "VOID") or status not in ("OPEN", "SUSPENDED", "SETTLED", "VOID"):
        fail("INVALID_TRANSITION", "Market is already final.")
    audit(db, market, "STATUS_CHANGED", actor, previous=market.status, status=status)
    market.status = status
    market.version += 1


@dataclass(frozen=True)
class Quote:
    back: Decimal
    lay: Decimal
    version: int
    expires_at: datetime

    def view(self):
        return dict(
            back=str(self.back),
            lay=str(self.lay),
            version=self.version,
            expiresAt=self.expires_at.astimezone(timezone.utc).isoformat(),
        )


class OddsProvider(Protocol):
    def get_quote(self, market_id: int, selection_id: int) -> Quote: ...


def validate_price(price):
    if (
        price <= Decimal("1.01")
        or price < Decimal(settings.EXCHANGE_MIN_ODDS)
        or price > settings.CRICKET_EXCHANGE_MAX_ODDS
        or price % Decimal(settings.EXCHANGE_TICK_SIZE)
    ):
        fail("INVALID_ODDS", "Odds are outside the configured price ladder.")


class MarketQuotes:
    def __init__(self, db):
        self.db = db

    def get_quote(self, market_id, selection_id):
        market = self.db.get(Market, market_id)
        selection = self.db.get(Selection, selection_id)
        if not selection or selection.market_id != market_id:
            fail("INVALID_SELECTION", "Selection does not belong to this market.")
        return Quote(
            selection.odds_back,
            selection.odds_lay,
            market.version,
            min(selection.updated_at + timedelta(seconds=settings.QUOTE_TTL_SECONDS), market.closes_at),
        )


class MatchState(NamedTuple):
    teams: list[tuple[str, str]]
    starts_at: datetime | None
    live: bool
    completed: bool
    toss_winner: str | None
    prices: dict[str, tuple[Decimal, Decimal]]
    suspended: bool
    live_until: datetime


def source_state(db, match_id) -> MatchState:
    if match_id == DEMO_MATCH_ID:
        item = db.scalar(
            select(CricketDemoMatchState)
            .where(CricketDemoMatchState.id == match_id)
            .with_for_update(read=True)
        )
        state = json.loads(item.payload) if item else _initial_state()
        view = _match_view(state, item.updated_at if item else now())
        teams = [(view[k]["code"], view[k]["name"]) for k in ("home", "away")]
        prices = view["markets"]["matchWinner"]["exchangeQuotes"]
        quotes = {
            code: tuple(Decimal(str(prices[k][side])) for side in ("back", "lay"))
            for k, (code, _) in zip(("home", "away"), teams)
        }
        return MatchState(
            teams,
            None,
            True,
            view["category"] == "COMPLETED",
            None,
            quotes,
            False,
            now() + timedelta(seconds=settings.QUOTE_TTL_SECONDS),
        )
    match = db.scalar(
        select(CricketMatch)
        .where(CricketMatch.id == match_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    if not match or not match_id.startswith("cric_api_"):
        fail("MATCH_NOT_FOUND", "CricketData match has not been ingested.")
    teams = [(match.home_code, match.home_name), (match.away_code, match.away_name)]
    prices = dict(settings.CRICKET_MATCH_ODDS)
    # Legacy match odds are pre-match estimates. Live prices belong to this market.
    if match.match_type.upper() == "TEST":
        teams.append(("DRAW", "Draw"))
    live_until = (match.updated_at or datetime(1970, 1, 1)).replace(tzinfo=timezone.utc) + timedelta(
        seconds=max(60, settings.CRICKET_LIVE_SYNC_INTERVAL_SECONDS * 4)
    )
    suspended = (
        (match.is_live and now() >= live_until)
        or match.category == "STALE"
        or any(
            word in (match.status_text or "").lower()
            for word in ("suspend", "abandon", "cancel", "interrupted")
        )
    )
    return MatchState(
        teams,
        match.scheduled_at.replace(tzinfo=timezone.utc) if match.scheduled_at else None,
        match.is_live,
        bool(match.is_completed or match.match_winner or match.match_status in ("VOID", "SETTLED")),
        match.toss_winner,
        prices,
        suspended,
        live_until,
    )


def terms(state: MatchState, kind):
    if kind == "TOSS":
        prices = {
            code: settings.CRICKET_TOSS_ODDS.get(code, (Decimal("1.95"), Decimal("1.95")))
            for code, _ in state.teams
            if code != "DRAW"
        }
        return (
            prices,
            state.starts_at or datetime(1970, 1, 1, tzinfo=timezone.utc),
            bool(
                state.starts_at
                and not (state.live or state.completed or state.toss_winner or state.suspended)
            ),
        )
    return (
        state.prices,
        state.live_until,
        state.live
        and not (state.completed or state.suspended)
        and all(code in state.prices for code, _ in state.teams),
    )


def suspend_closed_markets(db):
    """Sweep open markets in bounded batches. Placement independently enforces the deadline."""
    stale_before = now() - timedelta(seconds=max(60, settings.CRICKET_LIVE_SYNC_INTERVAL_SECONDS * 4))
    candidates = (
        select(Market)
        .outerjoin(CricketMatch, CricketMatch.id == Market.match_id)
        .where(
            Market.status == "OPEN",
            or_(
                Market.closes_at <= now(),
                CricketMatch.is_completed.is_(True),
                CricketMatch.category == "STALE",
                and_(
                    Market.market_type == "TOSS",
                    or_(CricketMatch.is_live.is_(True), CricketMatch.toss_winner.is_not(None)),
                ),
                and_(
                    Market.market_type == "MATCH_WINNER",
                    or_(
                        CricketMatch.is_live.is_(False),
                        CricketMatch.updated_at < stale_before.replace(tzinfo=None),
                    ),
                ),
                CricketMatch.status_text.op("~*")("suspend|abandon|cancel|interrupted"),
            ),
        )
        .order_by(Market.id)
        .limit(500)
        .with_for_update(of=Market, skip_locked=True)
    )
    for market in db.scalars(candidates):
        _, close, eligible = terms(source_state(db, market.match_id), market.market_type)
        if not eligible or now() >= min(close, market.closes_at):
            transition(db, market, "SUSPENDED", "worker")


def local_match_id(match_id):
    if match_id == DEMO_MATCH_ID or match_id.startswith("cric_api_"):
        return match_id
    return "cric_api_" + match_id


def ensure_markets(db, match_id):
    # Insert/lock both markets in fixed order before reading the provider state.
    match_id = local_match_id(match_id)
    if len(match_id) > 64:
        fail("MATCH_NOT_FOUND", "Invalid CricketData match ID.")
    result = []
    for kind in ("MATCH_WINNER", "TOSS"):
        t = now()
        created = db.scalar(
            insert(Market)
            .values(match_id=match_id, market_type=kind, status="SUSPENDED", opens_at=t, closes_at=t)
            .on_conflict_do_nothing(index_elements=["match_id", "market_type"])
            .returning(Market.id)
        )
        m = db.scalar(
            select(Market)
            .where(Market.match_id == match_id, Market.market_type == kind)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if created:
            audit(db, m, "CREATED", "provider", status=m.status)
        state = source_state(db, match_id)
        prices, close, eligible = terms(state, kind)
        selections = []
        if m.status not in ("SETTLED", "VOID"):
            m.closes_at = close
            transition(db, m, "OPEN" if eligible and now() < close else "SUSPENDED", "provider")
            if kind == "TOSS" and match_id == DEMO_MATCH_ID and state.completed and not state.toss_winner:
                void_market(db, m.id, "Demo completed without a toss result", None)
            for code, name in state.teams:
                if code not in prices:
                    continue
                back, lay = (decimal_input(p) for p in prices[code])
                validate_price(back)
                validate_price(lay)
                if lay < back:
                    fail("INVALID_ODDS", "Lay price must be at least the back price.")
                s = db.scalar(select(Selection).where(Selection.market_id == m.id, Selection.code == code))
                if s is None or (s.odds_back, s.odds_lay) != (back, lay):
                    if s is None:
                        s = Selection(market_id=m.id, code=code, name=name)
                        db.add(s)
                    s.odds_back, s.odds_lay = back, lay
                    m.version += 1
                    audit(db, m, "PRICE_CHANGED", "provider", code=code, back=str(back), lay=str(lay))
                s.updated_at = now()
        db.flush()
        for s in db.scalars(select(Selection).where(Selection.market_id == m.id).order_by(Selection.id)):
            selections.append(
                dict(id=s.id, code=s.code, name=s.name, quote=MarketQuotes(db).get_quote(m.id, s.id).view())
            )
        result.append(
            dict(
                id=m.id,
                marketType=kind,
                status=m.status,
                version=m.version,
                selections=selections,
                closesAt=m.closes_at.astimezone(timezone.utc).isoformat(),
            )
        )
    return result


def bet_view(b):
    return dict(
        id=str(b.id),
        marketId=b.market_id,
        selectionId=b.selection_id,
        side=b.side,
        stake=str(b.stake),
        odds=str(b.odds),
        liability=str(b.liability),
        potentialPayout=str(b.potential_payout),
        status=b.status,
        payout=None if b.payout is None else str(b.payout),
        createdAt=b.created_at.astimezone(timezone.utc).isoformat(),
    )


def place_bet(db, user_id, market_id, selection_id, side, stake, odds, idempotency_key):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", idempotency_key or ""):
        fail("INVALID_KEY", "Provide a valid Idempotency-Key.")
    stake, odds = decimal_input(stake), decimal_input(odds)
    digest = hashlib.sha256(
        json.dumps([market_id, selection_id, side, str(stake), str(odds)]).encode()
    ).hexdigest()
    lookup = select(Wager).where(Wager.user_id == user_id, Wager.idempotency_key == idempotency_key)

    def replay(b):
        if b.request_hash != digest:
            fail("IDEMPOTENCY_KEY_REUSED", "Key was used with different bet details.")
        return {**bet_view(b), "status": "OPEN", "payout": None}

    existing = db.scalar(lookup)
    if existing:
        return replay(existing)
    market = locked(db, Market, market_id)
    # Legacy cricket settlement holds the source match before acquiring wallets.
    state = source_state(db, market.match_id)
    wallet = Ledger.lock_for_user(db, user_id)
    existing = db.scalar(lookup)
    if existing:
        return replay(existing)
    user = db.get(User, user_id)
    if user.is_guest or not user.age_verified or user.status != "ACTIVE":
        fail("ACCOUNT_RESTRICTED", "An eligible verified account is required.")
    ComplianceGuard.verify_jurisdiction(user.state)
    ComplianceGuard.check_self_exclusion(db, user_id)
    prices, close, eligible = terms(state, market.market_type)
    if market.match_id == DEMO_MATCH_ID:
        fail("DEMO_ONLY", "Use the simulated demo bet endpoint for this match.")
    if market.status != "OPEN" or not eligible or now() >= min(close, market.closes_at):
        fail("MARKET_CLOSED", "Market is closed.")
    quote = MarketQuotes(db).get_quote(market_id, selection_id)
    if side not in ("BACK", "LAY") or not Decimal(settings.EXCHANGE_MIN_STAKE) <= stake <= Decimal(
        settings.EXCHANGE_MAX_STAKE
    ):
        fail("INVALID_BET", "Invalid side or stake outside limits.")
    validate_price(odds)
    code = db.get(Selection, selection_id).code
    if code not in prices:
        fail("MARKET_CLOSED", "Selection prices are unavailable.")
    back, lay = prices[code]
    validate_price(back)
    validate_price(lay)
    if lay < back:
        fail("INVALID_ODDS", "Lay price must be at least the back price.")
    price = back if side == "BACK" else lay
    improvement = price - odds if side == "BACK" else odds - price
    if (
        quote.expires_at <= now()
        or (quote.back, quote.lay) != (back, lay)
        or not 0 <= improvement <= settings.PRICE_TOLERANCE
    ):
        fresh = Quote(
            back, lay, market.version, min(close, now() + timedelta(seconds=settings.QUOTE_TTL_SECONDS))
        )
        fail("PRICE_CHANGED", "Refresh the market quote.", fresh.view())
    liability = stake if side == "BACK" else q2(stake * (price - 1))
    payout = q2(stake * price) if side == "BACK" else q2(liability + stake)
    if liability <= 0:
        fail("INVALID_BET", "The stake must reserve at least one cent.")
    open_bets = select(Wager).where(Wager.market_id == market_id, Wager.status == "OPEN").subquery()

    def total(expression, predicate):
        return db.scalar(select(func.coalesce(func.sum(expression), 0)).where(predicate))

    if total(open_bets.c.liability, open_bets.c.user_id == user_id) + liability > Decimal(
        settings.EXCHANGE_MAX_USER_MARKET_EXPOSURE
    ) or total(
        open_bets.c.potential_payout - open_bets.c.liability, open_bets.c.selection_id == selection_id
    ) + payout - liability > Decimal(settings.EXCHANGE_HOUSE_MARKET_EXPOSURE_CAP):
        fail("EXPOSURE_LIMIT", "Market exposure limit reached.")
    # A lay on one team can win when another selection wins. Cap combined
    # winning-bet exposure for every possible result, without netting losses.
    selection_ids = db.scalars(select(Selection.id).where(Selection.market_id == market_id)).all()
    for outcome in selection_ids:
        winners = or_(
            and_(open_bets.c.side == "BACK", open_bets.c.selection_id == outcome),
            and_(open_bets.c.side == "LAY", open_bets.c.selection_id != outcome),
        )
        additional = payout - liability if (selection_id == outcome) == (side == "BACK") else Decimal("0.00")
        if total(open_bets.c.potential_payout - open_bets.c.liability, winners) + additional > Decimal(
            settings.EXCHANGE_HOUSE_MARKET_EXPOSURE_CAP
        ):
            fail("EXPOSURE_LIMIT", "Combined outcome exposure limit reached.")
    if wallet.cash_balance < liability:
        fail("INSUFFICIENT_BALANCE", "Insufficient main wallet cash.")
    recent = db.scalar(
        select(func.count(Wager.id)).where(
            Wager.user_id == user_id, Wager.created_at >= now() - timedelta(minutes=1)
        )
    )
    if recent >= settings.EXCHANGE_ORDERS_PER_MINUTE:
        fail("RATE_LIMITED", "Bet limit reached. Try again later.")
    placed_at = now()
    if placed_at >= min(close, market.closes_at):
        fail("MARKET_CLOSED", "Market is closed.")
    if placed_at >= quote.expires_at:
        fail("PRICE_CHANGED", "Refresh the market quote.", quote.view())
    b = Wager(
        id=uuid4(),
        user_id=user_id,
        market_id=market_id,
        selection_id=selection_id,
        side=side,
        stake=stake,
        odds=price,
        liability=liability,
        potential_payout=payout,
        status="OPEN",
        idempotency_key=idempotency_key,
        request_hash=digest,
        created_at=placed_at,
    )
    db.add(b)
    db.flush()
    movement(db, wallet, b, "DEBIT", liability)
    audit(db, market, "BET_PLACED", user_id, betId=str(b.id), debit=str(liability))
    return bet_view(b)


def movement(db, wallet, b, kind, amount):
    method, entry = {
        "DEBIT": (Ledger.debit, "BET_DEBIT"),
        "PAYOUT": (Ledger.credit, "BET_PAYOUT"),
        "COMMISSION": (Ledger.debit, "EXCHANGE_COMMISSION"),
        "REFUND": (Ledger.refund, "BET_REFUND"),
    }[kind]
    method(
        db, wallet.id, "cash_balance", amount, entry, f"CRICKET_BET:{b.id}:{kind}", "CRICKET_BET", str(b.id)
    )


def _finish(db, market_id, winner, reason, actor):
    market = locked(db, Market, market_id)
    target = "VOID" if reason is not None else "SETTLED"
    summary = dict(betsSettled=0, totalPaid=Decimal("0.00"), totalLost=Decimal("0.00"))
    if market.status == target and market.result_selection_id == winner:
        return {**summary, "totalPaid": "0.00", "totalLost": "0.00"}
    if market.status in ("VOID", "SETTLED"):
        fail("INVALID_TRANSITION", "Market has already been finalized.")
    if target == "SETTLED" and not db.scalar(
        select(Selection.id).where(Selection.id == winner, Selection.market_id == market_id)
    ):
        fail("INVALID_SELECTION", "Winner must belong to the market.")
    rate = Decimal(settings.EXCHANGE_COMMISSION_RATE)
    if not 0 <= rate <= 1:
        fail("INVALID_COMMISSION", "Invalid commission rate.")
    transition(db, market, target, actor)
    market.result_selection_id, market.settled_at, market.settled_by = winner, now(), actor
    pending = (Wager.market_id == market_id, Wager.status == "OPEN")
    users = select(Wager.user_id).where(*pending)
    # Consume the lock query in user order, keeping only each settlement batch in memory.
    locks = select(Wallet.id).where(Wallet.user_id.in_(users)).order_by(Wallet.user_id).with_for_update()
    for _ in db.scalars(locks.execution_options(yield_per=500)).partitions(500):
        pass
    while batch := db.scalars(
        select(Wager).where(*pending).order_by(Wager.id).limit(500).with_for_update(skip_locked=True)
    ).all():
        wallets = {
            w.user_id: w
            for w in db.scalars(
                select(Wallet)
                .where(Wallet.user_id.in_({bet.user_id for bet in batch}))
                .execution_options(populate_existing=True)
            )
        }
        for b in batch:
            won = (b.selection_id == winner) == (b.side == "BACK")
            b.status = "VOID" if reason is not None else "WON" if won else "LOST"
            b.payout = b.liability if b.status == "VOID" else b.potential_payout if won else Decimal("0.00")
            b.settled_at = market.settled_at
            if b.payout:
                movement(db, wallets[b.user_id], b, "REFUND" if reason is not None else "PAYOUT", b.payout)
                fee = q2((b.payout - b.liability) * rate)
                if fee:
                    movement(db, wallets[b.user_id], b, "COMMISSION", fee)
                summary["totalPaid"] += b.payout - fee
            else:
                summary["totalLost"] += b.liability
            summary["betsSettled"] += 1
        db.flush()
    if db.scalar(select(Wager.id).where(*pending).limit(1)):
        fail("SETTLEMENT_BUSY", "A wager is locked. Retry the entire settlement.")
    summary.update(totalPaid=str(summary["totalPaid"]), totalLost=str(summary["totalLost"]))
    audit(db, market, target, actor, winner=winner, reason=reason, **summary)
    return summary


def settle_market(db, market_id, winning_selection_id, actor_id):
    market = locked(db, Market, market_id)
    if market.match_id == DEMO_MATCH_ID and market.market_type == "TOSS":
        return void_market(db, market_id, "Demo has no official toss result", actor_id)
    summary = _finish(db, market_id, winning_selection_id, None, actor_id)
    if market.match_id == DEMO_MATCH_ID:
        toss = db.scalar(
            select(Market.id).where(Market.match_id == DEMO_MATCH_ID, Market.market_type == "TOSS")
        )
        if toss is not None:
            void_market(db, toss, "Demo has no official toss result", actor_id)
    return summary


def void_market(db, market_id, reason, actor_id):
    if not reason or not reason.strip():
        fail("REASON_REQUIRED", "Void requires a reason.")
    return _finish(db, market_id, None, reason.strip(), actor_id)


def my_bets(db, user_id, match_id=None, cursor=None, limit=50):
    query = select(Wager).where(Wager.user_id == user_id)
    if match_id:
        query = query.join(Market).where(Market.match_id == local_match_id(match_id))
    if cursor:
        anchor = db.scalar(select(Wager).where(Wager.id == cursor, Wager.user_id == user_id))
        if not anchor:
            fail("INVALID_CURSOR", "Unknown bet cursor.")
        query = query.where(tuple_(Wager.created_at, Wager.id) < tuple_(anchor.created_at, anchor.id))
    rows = db.scalars(query.order_by(Wager.created_at.desc(), Wager.id.desc()).limit(limit + 1)).all()
    return dict(
        bets=[bet_view(b) for b in rows[:limit]],
        nextCursor=str(rows[limit - 1].id) if len(rows) > limit else None,
    )
