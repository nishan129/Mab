from __future__ import annotations

import base64
import hashlib
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.core.compliance_guard import compliance_guard
from app.core.exceptions import AppException
from app.models.betting import Bet
from app.models.compliance import AuditLog, IdempotencyRecord
from app.models.game import Game
from app.models.road_crossing import RoadAction, RoadResolution, RoadRound, RoadRuleset
from app.models.user import User
from app.models.wallet import Wallet, WalletEntryType, WalletHold
from app.repositories.outbox import add_outbox_event, producer_enabled
from app.services.idempotency_service import execute_idempotent
from app.services.game_service import GameService
from app.services.road_crossing_rng import (create_commitment as make_commitment, create_result_receipt,
    decrypt_seed, lane_result, public_key_info, verify_receipt)
from app.services.road_crossing_rules import (MULTIPLIERS_BPS, PROBABILITY_SCALE, RULESET_HASH,
    RULESET_ID, SURVIVAL_THRESHOLDS, TERMS, FREE_RULESET_ID, FREE_RULESET_HASH, FREE_TERMS, gross_payout_minor, public_terms,
    valid_free_ruleset)
from app.services.wallet_ledger_service import WalletLedgerService
from app.services.runtime_cache import get_json, set_json

logger = logging.getLogger("sat_gaming.road_crossing")
ROUND_TTL = timedelta(minutes=5)
HARD_ROUND_TTL = timedelta(minutes=30)
COMMITMENT_TTL = timedelta(minutes=2)


class FreeRoadRulesetMismatch(RuntimeError):
    """The stored free ruleset does not match a supported immutable version."""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _error(status: int, message: str, code: str):
    raise AppException(status=status, message=message, message_code=code)


def get_ruleset(session: Session, ruleset_id: str = RULESET_ID) -> RoadRuleset | None:
    return session.get(RoadRuleset, ruleset_id)


def ensure_default_ruleset(session: Session) -> RoadRuleset:
    """Install the hash-pinned draft ruleset when bootstrapping a fresh database."""
    row = session.get(RoadRuleset, RULESET_ID)
    if row is None:
        row = RoadRuleset(id=RULESET_ID, difficulty="easy", version=1, terms=TERMS,
            rules_hash=RULESET_HASH, status="DRAFT")
        session.add(row)
        session.flush()
    ensure_free_ruleset(session)
    return row


def ensure_free_ruleset(session: Session) -> RoadRuleset:
    row = session.get(RoadRuleset, FREE_RULESET_ID)
    if row is None:
        try:
            with session.begin_nested():
                row = RoadRuleset(id=FREE_RULESET_ID, difficulty="free", version=1, terms=FREE_TERMS,
                    rules_hash=FREE_RULESET_HASH, status="DRAFT")
                session.add(row)
                session.flush()
        except IntegrityError:
            row = session.get(RoadRuleset, FREE_RULESET_ID)
            if row is None:
                raise
    if not valid_free_ruleset(row):
        raise FreeRoadRulesetMismatch("Free Road Crossing ruleset does not match the pinned rules")
    return row


def _approved_rulesets():
    return select(RoadRuleset).where(
        RoadRuleset.id != FREE_RULESET_ID, RoadRuleset.status == "ACTIVE",
        RoadRuleset.submitted_by != RoadRuleset.approved_by,
        RoadRuleset.submitted_at.is_not(None), RoadRuleset.approved_at.is_not(None),
    ).order_by(RoadRuleset.difficulty, RoadRuleset.version.desc())


def paid_mode_availability(session: Session) -> tuple[bool, str | None]:
    if not settings.ROAD_CROSSING_WAGERING_ENABLED:
        return False, "Road Crossing wagering is paused."
    if session.scalar(_approved_rulesets().limit(1)) is None:
        return False, "An approved Road Crossing ruleset is not active."
    game = session.get(Game, "road_crossing")
    if game is None:
        return False, "Road Crossing is missing from the game catalog."
    if game.status != "ACTIVE":
        return False, "Road Crossing Pay Mode is paused in the game catalog."
    return True, None


def require_eligible(user: User, session: Session) -> None:
    if user.is_guest or user.status != "ACTIVE" or not user.age_verified:
        _error(403, "This account cannot use Road Crossing.", "ROAD_ACCOUNT_INELIGIBLE")
    compliance_guard.verify_jurisdiction(user.state)
    compliance_guard.check_self_exclusion(session, user.id)


def _round_query(round_id: str, user_id: int | None = None, *, lock: bool = False):
    query = select(RoadRound).options(selectinload(RoadRound.ruleset)).where(RoadRound.id == round_id)
    if user_id is not None:
        query = query.where(RoadRound.user_id == user_id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    return query


def _snapshot(session: Session, row: RoadRound, *, wallet: Wallet | None = None, include_wallet: bool = True) -> dict:
    if row.ruleset_id == FREE_RULESET_ID:
        from app.services.road_crossing_free_service import free_snapshot
        return free_snapshot(row)
    terms = row.ruleset.terms
    current_bps = terms["multipliers_bps"][row.last_safe_lane - 1] if row.last_safe_lane else None
    next_bps = terms["multipliers_bps"][row.last_safe_lane] if row.last_safe_lane < terms["lane_count"] else None
    if include_wallet and wallet is None and row.user_id:
        wallet = session.scalar(select(Wallet).where(Wallet.user_id == row.user_id).execution_options(populate_existing=True))
    return {"mode": "PAY", "roundId": row.id, "version": row.version, "status": row.status,
        "reason": row.result_reason, "rulesetId": row.ruleset_id, "rulesHash": row.ruleset.rules_hash,
        "difficulty": row.ruleset.difficulty, "currency": row.currency, "stakeMinor": row.stake_minor,
        "multipliersBps": terms["multipliers_bps"],
        "lastSafeLane": row.last_safe_lane, "attemptedLane": row.attempted_lane,
        "currentMultiplierBps": current_bps, "nextMultiplierBps": next_bps,
        "cashoutMinor": row.gross_offered_minor, "grossPaidMinor": row.gross_paid_minor,
        "refundMinor": row.refund_minor, "netMinor": row.net_result_minor,
        "availableActions": _available_actions(row), "serverTime": _utcnow().isoformat() + "Z",
        "expiresAt": (row.expires_at.isoformat() + "Z") if row.expires_at else None,
        "settledAt": (row.settled_at.isoformat() + "Z") if row.settled_at else None,
        "availableCashMinor": int(Decimal(wallet.cash_balance) * 100) if wallet else None,
        "walletBalanceMinor": int((Decimal(wallet.cash_balance) + Decimal(wallet.bonus_balance)) * 100) if wallet else None,
        "walletVersion": wallet.balance_version if wallet else None}


def _available_actions(row: RoadRound) -> list[str]:
    if row.status == "COMMITTED":
        return ["PLAY"]
    if row.status == "ACTIVE":
        actions = ["ADVANCE"]
        if row.last_safe_lane > 0:
            actions.append("CASH_OUT")
        else:
            actions.append("RETURN")
        return actions
    if row.status == "REVIEW_REQUIRED":
        return []
    return []


def _active(session: Session, user_id: int) -> RoadRound | None:
    return session.scalar(select(RoadRound).options(selectinload(RoadRound.ruleset)).where(
        RoadRound.user_id == user_id, RoadRound.status.in_(("COMMITTED", "ACTIVE", "REVIEW_REQUIRED")))
        .order_by(RoadRound.created_at.desc()).limit(1))


def current_round(session: Session, user_id: int) -> RoadRound | None:
    """Resolve a due round before deciding which mode owns the session."""
    row = _active(session, user_id)
    if row and row.status in {"COMMITTED", "ACTIVE"} and row.expires_at and row.expires_at <= _utcnow():
        row = process_timeout(session, row.id)
        if row and row.status not in {"COMMITTED", "ACTIVE", "REVIEW_REQUIRED"}:
            return None
    return row


def _terms_public(ruleset: RoadRuleset) -> dict:
    return {"id": ruleset.id, "difficulty": ruleset.difficulty, "version": ruleset.version,
        "hash": ruleset.rules_hash, **public_terms(ruleset.terms), "approvalStatus": ruleset.status}


def config_view(session: Session) -> dict:
    approved = session.scalars(_approved_rulesets()).all()
    display = approved[0] if approved else get_ruleset(session)
    wagering_enabled, unavailable = paid_mode_availability(session)
    return {"gameId": "road_crossing", "mode": "PAY", "currency": "INR", "available": display is not None,
        "freePlayEnabled": settings.ROAD_CROSSING_FREE_PLAY_ENABLED,
        "rulesets": [_terms_public(rule) for rule in approved],
        "wageringEnabled": wagering_enabled, "availabilityReason": unavailable,
        "serverTime": _utcnow().isoformat() + "Z", "ruleset": _terms_public(display) if display else None,
        "fairness": {"protocol": "road-crossing-hmac-rejection-v1", **public_key_info()}}


def game_state(session: Session, user: User) -> dict:
    active = current_round(session, user.id)
    blocked = active is not None and active.ruleset_id == FREE_RULESET_ID
    wagering_enabled, unavailable = paid_mode_availability(session)
    if blocked:
        wagering_enabled, unavailable = False, "Finish the free run first."
    wallet = session.scalar(select(Wallet).where(Wallet.user_id == user.id).execution_options(populate_existing=True))
    rounds = session.scalars(select(RoadRound).options(selectinload(RoadRound.ruleset)).where(
        RoadRound.user_id == user.id, RoadRound.bet_id.is_not(None)).order_by(
            RoadRound.created_at.desc(), RoadRound.id.desc()).limit(10)).all()
    return {"gameId": "road_crossing", "mode": "PAY", "wageringEnabled": wagering_enabled,
        "availabilityReason": unavailable, "serverTime": _utcnow().isoformat() + "Z",
        "currency": "INR", "cashBalanceMinor": int(Decimal(wallet.cash_balance) * 100) if wallet else 0,
        "walletBalanceMinor": int((Decimal(wallet.cash_balance) + Decimal(wallet.bonus_balance)) * 100) if wallet else 0,
        "walletVersion": wallet.balance_version if wallet else 0,
        "activeMode": ("FREE_PLAY" if blocked else "PAY") if active else None,
        "activeRound": _snapshot(session, active, wallet=wallet) if active and not blocked else None,
        "recentRounds": [_snapshot(session, row, include_wallet=False) for row in rounds]}


def create_commitment(session: Session, *, user_id: int, difficulty: str) -> dict:
    wagering_enabled, unavailable = paid_mode_availability(session)
    if not wagering_enabled:
        _error(503, unavailable, "ROAD_WAGERING_PAUSED")
    ruleset = session.scalar(_approved_rulesets().where(RoadRuleset.difficulty == difficulty.lower()).limit(1))
    if ruleset is None:
        _error(409, "That difficulty has no approved active ruleset.", "ROAD_RULESET_UNAVAILABLE")
    session.execute(select(User.id).where(User.id == user_id).with_for_update()).scalar_one()
    active = _active(session, user_id)
    now = _utcnow()
    if active:
        if active.ruleset_id == FREE_RULESET_ID:
            _error(409, "Finish the free-play round first.", "ROAD_ACTIVE_ROUND")
        if active.status == "COMMITTED" and active.expires_at and active.expires_at > now and active.ruleset_id == ruleset.id:
            return {"roundId": active.id, "version": active.version, "rulesetId": active.ruleset_id,
                "rulesHash": ruleset.rules_hash, "nonce": active.nonce, "commitment": active.commitment_hash,
                "commitmentReceipt": active.commitment_receipt, "expiresAt": active.expires_at.isoformat() + "Z"}
        if active.status == "COMMITTED":
            active.status = "EXPIRED"
            active.version += 1
            session.flush()
        else:
            _error(409, "Resolve the current round before starting another.", "ROAD_ACTIVE_ROUND")
    round_id, nonce = str(uuid.uuid4()), str(uuid.uuid4())
    commitment, receipt, encrypted, iv = make_commitment(round_id, ruleset.rules_hash, nonce)
    row = RoadRound(id=round_id, user_id=user_id, ruleset_id=ruleset.id, status="COMMITTED", version=0,
        nonce=nonce, commitment_hash=commitment, commitment_receipt=receipt,
        encrypted_server_seed=encrypted, server_seed_iv=iv, created_at=now,
        expires_at=now + COMMITMENT_TTL)
    session.add(row)
    session.flush()
    return {"roundId": row.id, "version": row.version, "rulesetId": ruleset.id,
        "rulesHash": ruleset.rules_hash, "nonce": nonce, "commitment": commitment,
        "commitmentReceipt": receipt, "expiresAt": row.expires_at.isoformat() + "Z"}


def _action(session: Session, row: RoadRound, *, action: str, outcome: str | None = None,
            lane: int | None = None, multiplier_bps: int | None = None,
            gross_minor: int | None = None, digest: str | None = None) -> RoadAction:
    result = RoadAction(round_id=row.id, version=row.version, action=action, outcome=outcome, lane=lane,
        multiplier_bps=multiplier_bps, gross_offered_minor=gross_minor, draw_digest=digest)
    session.add(result)
    session.flush()
    return result


def _event(session: Session, row: RoadRound, *, wallet_changed: bool = False) -> None:
    if not producer_enabled("ROAD_CROSSING_ROUND"):
        return
    snapshot = _snapshot(session, row)
    add_outbox_event(session, aggregate_type="road_round", aggregate_id=row.id,
        event_type="ROAD_CROSSING_ROUND", dedup_key=f"road:{row.id}:v{row.version}:round",
        payload={"userId": row.user_id, "message": {"type": "ROAD_ROUND_CHANGED", "eventId": f"road:{row.id}:v{row.version}:round", "data": snapshot}})
    if wallet_changed:
        add_outbox_event(session, aggregate_type="road_round", aggregate_id=row.id,
            event_type="ROAD_CROSSING_WALLET", dedup_key=f"road:{row.id}:v{row.version}:wallet",
            payload={"userId": row.user_id, "message": {"type": "ROAD_WALLET_CHANGED", "eventId": f"road:{row.id}:v{row.version}:wallet", "data": {"roundId": row.id, "version": row.version}}})


def _replay_actions(seed: bytes, row: RoadRound, action_rows: list[RoadAction]) -> None:
    previous = PROBABILITY_SCALE
    lane = 0
    thresholds = row.ruleset.terms["survival_thresholds"]
    for action in action_rows:
        if action.action not in {"ADVANCE", "FINISH"}:
            continue
        lane += 1
        safe, digest = lane_result(seed, row.id, row.nonce, row.client_seed, row.ruleset.rules_hash,
            lane, previous, int(thresholds[lane - 1]), int(row.ruleset.terms["probability_scale"]))
        expected = "FINISH" if action.action == "FINISH" and safe else ("SAFE" if safe else "COLLISION")
        if action.lane != lane or action.draw_digest != digest or action.outcome != expected:
            raise ValueError("Stored lane action failed deterministic verification")
        previous = int(thresholds[lane - 1])


# The ledger requires a distinct reference for each movement into frozen_game.
# Keep the original cash reference and key so existing rounds settle unchanged.
_STAKE_SOURCES = (
    ("cash_balance", "ROAD_ROUND", "reserve"),
    ("bonus_balance", "ROAD_ROUND_BONUS", "bonus"),
)


def _locked_stake_holds(session: Session, row: RoadRound) -> list[WalletHold]:
    if not row.wallet_hold_id or not row.stake_minor:
        return []
    sources = {f"road:{row.id}:{suffix}": (field, reference) for field, reference, suffix in _STAKE_SOURCES}
    holds = list(session.scalars(select(WalletHold).join(Wallet, Wallet.id == WalletHold.wallet_id)
        .where(Wallet.user_id == row.user_id, WalletHold.idempotency_key.in_(list(sources)))
        .order_by(WalletHold.id).with_for_update(of=WalletHold).execution_options(populate_existing=True)))
    if not holds or holds[0].id != row.wallet_hold_id or sum(h.amount for h in holds) != Decimal(row.stake_minor) / 100:
        return []
    if any(h.status != "ACTIVE" or h.user_id != row.user_id or h.reference_id != row.id
           or (h.field, h.reference_type) != sources[h.idempotency_key] for h in holds):
        return []
    return holds


def _finish_stake(session: Session, row: RoadRound, holds: list[WalletHold], *,
                  release: str | None = None, gross_minor: int = 0) -> None:
    WalletLedgerService.lock_for_user(session, row.user_id)
    for hold in holds:
        key = f"road:{row.id}:{release or 'settle'}"
        if hold.field == "bonus_balance":
            key += ":bonus"
        if release:
            WalletLedgerService.release(session, hold.id, key, entry_type=WalletEntryType.ROAD_RELEASE.value)
        else:
            # Consume each component, but credit the round's gross return only once.
            payout = gross_minor if hold.id == row.wallet_hold_id else 0
            WalletLedgerService.settle(session, hold.id, key, as_payout=payout > 0,
                payout_field="cash_balance", payout_amount=Decimal(payout) / 100 if payout else None,
                settle_amount=hold.amount, entry_type=WalletEntryType.ROAD_SETTLE.value)


def _terminal(session: Session, row: RoadRound, *, status: str, reason: str, gross_minor: int,
              refund_minor: int = 0, action_type: str, lane: int | None = None,
              digest: str | None = None) -> dict:
    bet = session.scalar(select(Bet).where(Bet.id == row.bet_id).with_for_update()
        .execution_options(populate_existing=True)) if row.bet_id else None
    holds = _locked_stake_holds(session, row)
    bet_consistent = bet is not None and bet.user_id == row.user_id and bet.status == "PENDING"
    if not bet_consistent or not holds:
        reason_code = "BET_INCONSISTENT" if not bet_consistent else "HOLD_INCONSISTENT"
        row.status, row.result_reason = "REVIEW_REQUIRED", reason_code
        row.version += 1
        _action(session, row, action="REVIEW", outcome=reason_code, lane=lane, digest=digest)
        _event(session, row)
        return _snapshot(session, row)

    row.status, row.result_reason = status, reason
    row.version += 1
    row.gross_paid_minor, row.refund_minor = gross_minor, refund_minor
    row.net_result_minor = gross_minor + refund_minor - int(row.stake_minor)
    row.settled_at = _utcnow()
    final_outcome = "COLLISION" if status == "LOST" else status
    final_action = _action(session, row, action=action_type, outcome=final_outcome, lane=lane,
        multiplier_bps=(int(row.ruleset.terms["multipliers_bps"][lane - 1]) if status == "LOST" and lane else
            (row.gross_offered_minor * 10_000 // int(row.stake_minor)) if row.gross_offered_minor and row.stake_minor else None),
        gross_minor=(0 if status == "LOST" else row.gross_offered_minor), digest=digest)
    history = list(session.scalars(select(RoadAction).where(RoadAction.round_id == row.id).order_by(RoadAction.version)).all())
    try:
        seed = decrypt_seed(row)
        _replay_actions(seed, row, history)
        receipt = create_result_receipt(row, history, status, gross_minor, refund_minor, row.net_result_minor)
        verified = verify_receipt(receipt)
        rules_hash = hashlib.sha256(json.dumps(row.ruleset.terms, sort_keys=True,
            separators=(",", ":")).encode("ascii")).hexdigest()
        if (verified.get("round_id") != row.id or verified.get("commitment") != row.commitment_hash
                or verified.get("rules_hash") != rules_hash):
            raise ValueError("Receipt did not match round commitment")
    except Exception:
        logger.exception("road_crossing.receipt_verification_failed round_id=%s", row.id)
        row.status, row.result_reason = "REVIEW_REQUIRED", "PROOF_INVALID"
        row.gross_paid_minor, row.refund_minor, row.net_result_minor, row.settled_at = None, 0, None, None
        final_action.action, final_action.outcome = "REVIEW", "PROOF_INVALID"
        _event(session, row)
        return _snapshot(session, row)

    _finish_stake(session, row, holds, release="release" if refund_minor else None, gross_minor=gross_minor)
    row.receipt = receipt
    row.encrypted_server_seed = None
    row.server_seed_iv = None
    if bet:
        bet.status = "CANCELLED" if refund_minor else "SETTLED"
        bet.win_amount = Decimal(gross_minor) / 100
        bet.refund_amount = Decimal(refund_minor) / 100
        bet.actual_profit_loss = Decimal(row.net_result_minor) / 100
        bet.multiplier = Decimal(gross_minor * 10000 // int(row.stake_minor)) / 10000 if gross_minor else Decimal("0")
        bet.result = reason
        bet.settled_at = row.settled_at
    _event(session, row, wallet_changed=True)
    return _snapshot(session, row)


def _timeout_locked(session: Session, row: RoadRound) -> RoadRound:
    if row.ruleset_id == FREE_RULESET_ID:
        from app.services.road_crossing_free_service import expire_free_round
        return expire_free_round(session, row)
    now = _utcnow()
    if row.status == "COMMITTED" and row.expires_at and row.expires_at <= now:
        row.status, row.version, row.result_reason = "EXPIRED", row.version + 1, "COMMITMENT_EXPIRED"
        return row
    if row.status != "ACTIVE" or not row.expires_at or row.expires_at > now:
        return row
    if row.last_safe_lane == 0:
        _terminal(session, row, status="REFUNDED", reason="TIMEOUT_UNPLAYED", gross_minor=0,
            refund_minor=int(row.stake_minor), action_type="TIMEOUT")
    else:
        _terminal(session, row, status="CASHED_OUT", reason="TIMEOUT", gross_minor=int(row.gross_offered_minor or 0),
            action_type="TIMEOUT")
    return row


def process_timeout(session: Session, round_id: str) -> RoadRound:
    row = session.scalar(_round_query(round_id, lock=True))
    if row is None:
        return None
    row = _timeout_locked(session, row)
    session.commit()
    session.refresh(row)
    return row


def _locked_owned(session: Session, user_id: int, round_id: str) -> RoadRound:
    row = session.scalar(_round_query(round_id, user_id, lock=True))
    if row is None or row.ruleset_id == FREE_RULESET_ID:
        _error(404, "Road Crossing round not found.", "ROAD_ROUND_NOT_FOUND")
    return row


def play(session: Session, *, user_id: int, round_id: str, expected_version: int,
         rules_hash: str, stake_minor: int, client_seed: str) -> dict:
    row = _locked_owned(session, user_id, round_id)
    if row.status != "COMMITTED" or row.version != expected_version:
        _error(409, "This round changed. Refresh the game before playing.", "ROAD_VERSION_CONFLICT")
    wagering_enabled, unavailable = paid_mode_availability(session)
    if not wagering_enabled:
        _error(503, unavailable, "ROAD_WAGERING_PAUSED")
    if row.expires_at is None or row.expires_at <= _utcnow():
        _error(409, "The game commitment expired. Prepare another round.", "ROAD_COMMITMENT_EXPIRED")
    # Serialize stake acceptance with rule retirement/pause. Re-read the
    # approved row under lock before the bet and main-wallet hold are created.
    rule = session.scalar(_approved_rulesets().where(RoadRuleset.id == row.ruleset_id)
        .with_for_update(read=True).execution_options(populate_existing=True))
    if rule is None or rule.rules_hash != rules_hash or rule.rules_hash != hashlib.sha256(
            json.dumps(rule.terms, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest():
        _error(409, "The game rules changed. Prepare a new round.", "ROAD_RULESET_CHANGED")
    terms = row.ruleset.terms
    if isinstance(stake_minor, bool) or not isinstance(stake_minor, int) or stake_minor < terms["minimum_stake_minor"] or stake_minor > terms["maximum_stake_minor"] or stake_minor % terms["stake_increment_minor"]:
        _error(422, "Stake is outside the allowed amount or increment.", "ROAD_INVALID_STAKE")
    if not isinstance(client_seed, str) or not 16 <= len(client_seed) <= 128 or not client_seed.isascii() or not all(ch.isalnum() or ch in "_-" for ch in client_seed):
        _error(422, "Client seed must contain 16–128 ASCII letters, digits, underscores or hyphens.", "ROAD_INVALID_CLIENT_SEED")
    bet_key = f"road:{row.id}"
    bet = Bet(user_id=user_id, provider_id="INTERNAL", game_id="road_crossing", game_name="Road Crossing",
        game_type=row.ruleset.difficulty, round_number=row.id, selected_option=row.ruleset.difficulty,
        result="IN_PROGRESS", bet_amount=Decimal(stake_minor) / 100, win_amount=Decimal("0"),
        refund_amount=Decimal("0"), actual_profit_loss=Decimal("0"), multiplier=Decimal("0"),
        status="PENDING", idempotency_key=bet_key)
    session.add(bet)
    session.flush()
    wallet = WalletLedgerService.lock_for_user(session, user_id)
    stake = Decimal(stake_minor) / 100
    if Decimal(wallet.cash_balance) + Decimal(wallet.bonus_balance) < stake:
        _error(400, "There is not enough main wallet balance for this stake.", "ROAD_INSUFFICIENT_FUNDS")
    cash = min(Decimal(wallet.cash_balance), stake)
    for (field, reference, suffix), amount in zip(_STAKE_SOURCES, (cash, stake - cash)):
        if not amount:
            continue
        hold = WalletLedgerService.hold(session, wallet.id, amount, f"road:{row.id}:{suffix}",
            field=field, reference_type=reference, reference_id=row.id,
            reserve_entry_type=WalletEntryType.ROAD_RESERVE.value)
        if row.wallet_hold_id is None:
            row.wallet_hold_id = hold["hold_id"]
    row.bet_id = bet.id
    row.status, row.version, row.stake_minor = "ACTIVE", row.version + 1, stake_minor
    row.client_seed, row.accepted_at = client_seed, _utcnow()
    row.hard_expires_at, row.expires_at = row.accepted_at + HARD_ROUND_TTL, row.accepted_at + ROUND_TTL
    _action(session, row, action="PLAY")
    _event(session, row, wallet_changed=True)
    return _snapshot(session, row, wallet=wallet)


def advance(session: Session, *, user_id: int, round_id: str, expected_version: int) -> dict:
    row = _locked_owned(session, user_id, round_id)
    row = _timeout_locked(session, row)
    if row.status != "ACTIVE":
        return _snapshot(session, row)
    wagering_enabled, _ = paid_mode_availability(session)
    if not wagering_enabled:
        _error(503, "Additional paid crossings are disabled. Resolve the existing round using cash out or return.", "ROAD_WAGERING_PAUSED")
    if row.version != expected_version:
        _error(409, "This round changed. Review the current offer before acting.", "ROAD_VERSION_CONFLICT")
    terms, lane = row.ruleset.terms, row.last_safe_lane + 1
    if lane > terms["lane_count"]:
        _error(409, "The finish lane is already resolved.", "ROAD_ROUND_FINISHED")
    try:
        seed = decrypt_seed(row)
    except Exception:
        row.status, row.result_reason = "REVIEW_REQUIRED", "SEED_UNAVAILABLE"
        row.version += 1
        _action(session, row, action="REVIEW", outcome=row.result_reason)
        _event(session, row)
        return _snapshot(session, row)
    previous = PROBABILITY_SCALE if lane == 1 else int(terms["survival_thresholds"][lane - 2])
    threshold = int(terms["survival_thresholds"][lane - 1])
    safe, digest = lane_result(seed, row.id, row.nonce, row.client_seed, row.ruleset.rules_hash,
        lane, previous, threshold, int(terms["probability_scale"]))
    if not safe:
        row.attempted_lane = lane
        result = _terminal(session, row, status="LOST", reason="COLLISION", gross_minor=0,
            action_type="ADVANCE", lane=lane, digest=digest)
        return result
    row.last_safe_lane, row.attempted_lane = lane, lane
    multiplier = int(terms["multipliers_bps"][lane - 1])
    offer = gross_payout_minor(int(row.stake_minor), multiplier)
    row.gross_offered_minor = offer
    row.expires_at = min(_utcnow() + ROUND_TTL, row.hard_expires_at)
    if lane == terms["lane_count"]:
        return _terminal(session, row, status="FINISHED", reason="FINISH", gross_minor=offer,
            action_type="FINISH", lane=lane, digest=digest)
    row.version += 1
    _action(session, row, action="ADVANCE", outcome="SAFE", lane=lane,
        multiplier_bps=multiplier, gross_minor=offer, digest=digest)
    _event(session, row)
    return _snapshot(session, row)


def cashout(session: Session, *, user_id: int, round_id: str, expected_version: int) -> dict:
    row = _locked_owned(session, user_id, round_id)
    row = _timeout_locked(session, row)
    if row.status != "ACTIVE":
        return _snapshot(session, row)
    if row.version != expected_version:
        _error(409, "This round changed. Review the current offer before cashing out.", "ROAD_VERSION_CONFLICT")
    if row.last_safe_lane == 0 or not row.gross_offered_minor:
        _error(409, "Return the unplayed stake instead of cashing out.", "ROAD_CASHOUT_UNAVAILABLE")
    return _terminal(session, row, status="CASHED_OUT", reason="PLAYER_CASHOUT",
        gross_minor=int(row.gross_offered_minor), action_type="CASH_OUT", lane=row.last_safe_lane)


def return_stake(session: Session, *, user_id: int, round_id: str, expected_version: int) -> dict:
    row = _locked_owned(session, user_id, round_id)
    row = _timeout_locked(session, row)
    if row.status != "ACTIVE":
        return _snapshot(session, row)
    if row.version != expected_version:
        _error(409, "This round changed. Refresh the game before returning the stake.", "ROAD_VERSION_CONFLICT")
    if row.last_safe_lane != 0:
        _error(409, "After a successful crossing, choose cash out or advance.", "ROAD_RETURN_UNAVAILABLE")
    return _terminal(session, row, status="REFUNDED", reason="UNPLAYED_RETURN", gross_minor=0,
        refund_minor=int(row.stake_minor), action_type="RETURN")


def execute_command(session: Session, *, user_id: int, path: str, key: str, body: dict, operation) -> dict:
    try:
        return execute_idempotent(session, user_id=user_id, command_type=path, key=key,
            body=body, request_path=path, operation=operation, durable=True)
    except HTTPException as exc:
        if exc.status_code == 409 and exc.detail == "A request with this Idempotency-Key is still in progress":
            _error(409, exc.detail, "ROAD_COMMAND_IN_PROGRESS")
        raise


def history_page(session: Session, user_id: int, *, cursor: str | None, limit: int) -> dict:
    query = select(RoadRound).options(selectinload(RoadRound.ruleset)).where(
        RoadRound.user_id == user_id, RoadRound.bet_id.is_not(None)).order_by(RoadRound.created_at.desc(), RoadRound.id.desc())
    if cursor:
        try:
            decoded = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode("ascii")
            stamp, identifier = decoded.split("|", 1)
            parsed = datetime.fromisoformat(stamp)
            uuid.UUID(identifier)
        except Exception:
            _error(422, "The history cursor is invalid.", "ROAD_INVALID_CURSOR")
        query = query.where((RoadRound.created_at < parsed) | ((RoadRound.created_at == parsed) & (RoadRound.id < identifier)))
    rows = session.scalars(query.limit(limit + 1)).all()
    more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = None
    if more and rows:
        raw = f"{rows[-1].created_at.isoformat()}|{rows[-1].id}".encode("ascii")
        next_cursor = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    return {"items": [_snapshot(session, row, include_wallet=False) for row in rows], "nextCursor": next_cursor, "hasMore": more}


def live_wins(session: Session) -> list[dict]:
    cache_key = f"sat:{settings.ENVIRONMENT}:road:live-wins:v1"
    cached = get_json(cache_key)
    if isinstance(cached, list):
        return cached
    rows = session.execute(select(Bet, User.nickname).join(User, User.id == Bet.user_id).where(
        Bet.game_id == "road_crossing", Bet.status == "SETTLED", Bet.settled_at.is_not(None),
        Bet.actual_profit_loss > 0).order_by(Bet.settled_at.desc(), Bet.id.desc()).limit(12)).all()
    result = [{"id": f"road:{bet.id}", "username": f"{(nickname or 'Player')[:4]}***",
        "gameName": "Road Crossing", "amount": float(bet.actual_profit_loss), "status": "WON",
        "settledAt": bet.settled_at.isoformat() + "Z"} for bet, nickname in rows]
    set_json(cache_key, result, 5)
    return result


def due_round_ids(session: Session, *, limit: int = 50) -> list[str]:
    now = _utcnow()
    return list(session.scalars(select(RoadRound.id).where(
        RoadRound.status.in_(("COMMITTED", "ACTIVE")), RoadRound.expires_at <= now)
        .order_by(RoadRound.expires_at, RoadRound.id).limit(limit)).all())


def recover_expired_rounds(session_factory, *, limit: int = 50) -> int:
    with session_factory() as session:
        ids = due_round_ids(session, limit=limit)
    count = 0
    for round_id in ids:
        with session_factory() as session:
            row = session.scalar(_round_query(round_id, lock=True))
            if row and row.status in {"COMMITTED", "ACTIVE"} and row.expires_at and row.expires_at <= _utcnow():
                _timeout_locked(session, row)
                session.commit()
                count += 1
            else:
                session.rollback()
    return count


def submit_ruleset(session: Session, *, ruleset_id: str, admin_id: int, reason: str) -> dict:
    if ruleset_id == FREE_RULESET_ID:
        _error(409, "Free-play rules cannot be submitted for paid wagering.", "ROAD_FREE_RULESET")
    row = session.scalar(select(RoadRuleset).where(RoadRuleset.id == ruleset_id).with_for_update())
    if row is None or not reason.strip():
        _error(404 if row is None else 422, "Ruleset or approval reason is invalid.", "ROAD_RULESET_NOT_FOUND")
    # Allow recovery of a stale ACTIVE ruleset whose approval evidence or
    # catalog entry is incomplete. Reactivation still requires two admins.
    game = session.get(Game, "road_crossing")
    catalog_inactive = game is None or game.status != "ACTIVE"
    needs_reapproval = row.status == "ACTIVE" and (catalog_inactive or session.scalar(
        _approved_rulesets().where(RoadRuleset.id == row.id)) is None)
    incomplete_submission = row.status == "PENDING_APPROVAL" and (row.submitted_by is None or row.submitted_at is None)
    if row.status not in {"DRAFT", "PAUSED", "RETIRED"} and not (needs_reapproval or incomplete_submission):
        _error(409, "Ruleset is not available for approval submission.", "ROAD_RULESET_STATE")
    row.status, row.submitted_by, row.submitted_at, row.approved_by, row.approved_at = "PENDING_APPROVAL", admin_id, _utcnow(), None, None
    session.add(AuditLog(admin_id=admin_id, action="ROAD_RULESET_SUBMITTED", target_type="ROAD_RULESET",
        target_id=row.id, details=f"{row.rules_hash}; {reason.strip()[:450]}"))
    session.commit()
    return {"rulesetId": row.id, "status": row.status, "submittedBy": admin_id}


def approve_ruleset(session: Session, *, ruleset_id: str, admin_id: int, reason: str) -> dict:
    if ruleset_id == FREE_RULESET_ID:
        _error(409, "Free-play rules cannot be approved for paid wagering.", "ROAD_FREE_RULESET")
    row = session.scalar(select(RoadRuleset).where(RoadRuleset.id == ruleset_id).with_for_update())
    if row is None:
        _error(404, "Road Crossing ruleset not found.", "ROAD_RULESET_NOT_FOUND")
    if (row.status != "PENDING_APPROVAL" or row.submitted_by is None or row.submitted_at is None
            or row.submitted_by == admin_id or not reason.strip()):
        _error(409, "Approval requires a different administrator and a submitted ruleset.", "ROAD_RULESET_APPROVAL_REQUIRED")
    if row.rules_hash != hashlib.sha256(json.dumps(row.terms, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest():
        _error(409, "The ruleset terms do not match the recorded hash.", "ROAD_RULESET_CHANGED")
    for active in session.scalars(select(RoadRuleset).where(RoadRuleset.status == "ACTIVE",
            RoadRuleset.difficulty == row.difficulty, RoadRuleset.id != FREE_RULESET_ID).with_for_update()).all():
        active.status = "RETIRED"
    row.status, row.approved_by, row.approved_at = "ACTIVE", admin_id, _utcnow()
    game = session.get(Game, "road_crossing")
    if game is None:
        game, _ = GameService.ensure_road_crossing_game(session)
    game.status = "ACTIVE"
    session.add(AuditLog(admin_id=admin_id, action="ROAD_RULESET_APPROVED", target_type="ROAD_RULESET",
        target_id=row.id, details=f"{row.rules_hash}; {reason.strip()[:450]}"))
    session.commit()
    GameService.invalidate_cache()
    return {"rulesetId": row.id, "status": row.status, "approvedBy": admin_id, "rulesHash": row.rules_hash}


def pause_wagering(session: Session, *, admin_id: int, reason: str) -> dict:
    if not reason.strip():
        _error(422, "A pause reason is required.", "ROAD_PAUSE_REASON_REQUIRED")
    for row in session.scalars(select(RoadRuleset).where(RoadRuleset.status == "ACTIVE",
            RoadRuleset.id != FREE_RULESET_ID).with_for_update()).all():
        row.status = "PAUSED"
    game = session.get(Game, "road_crossing")
    if game:
        game.status = "PAUSED"
    session.add(AuditLog(admin_id=admin_id, action="ROAD_WAGERING_PAUSED", target_type="GAME",
        target_id="road_crossing", details=reason.strip()[:500]))
    session.commit()
    GameService.invalidate_cache()
    return {"gameId": "road_crossing", "wageringEnabled": False}


def request_refund_resolution(session: Session, *, round_id: str, admin_id: int, reason: str, key: str) -> dict:
    row = session.scalar(select(RoadRound).where(RoadRound.id == round_id).with_for_update())
    if row is None or row.status != "REVIEW_REQUIRED":
        _error(409 if row else 404, "Only a round in review can receive a refund request.", "ROAD_REVIEW_REQUIRED")
    request_key = f"{admin_id}:{hashlib.sha256(key.encode('utf-8')).hexdigest()}"
    existing = session.scalar(select(RoadResolution).where(RoadResolution.request_key == request_key))
    if existing:
        if existing.round_id != round_id or existing.requested_by != admin_id or existing.reason != reason:
            _error(409, "The idempotency key was used for a different resolution.", "ROAD_IDEMPOTENCY_CONFLICT")
        return {"resolutionId": existing.id, "status": existing.status}
    if not reason.strip() or len(reason) > 500:
        _error(422, "A resolution reason is required.", "ROAD_RESOLUTION_REASON_REQUIRED")
    resolution = RoadResolution(id=str(uuid.uuid4()), round_id=round_id, requested_by=admin_id,
        action="REFUND", status="PENDING", reason=reason.strip(), request_key=request_key)
    session.add(resolution)
    session.add(AuditLog(admin_id=admin_id, action="ROAD_REFUND_REQUESTED", target_type="ROAD_ROUND",
        target_id=round_id, details=f"resolution={resolution.id}; {reason.strip()[:440]}"))
    return {"resolutionId": resolution.id, "status": resolution.status}


def approve_refund_resolution(session: Session, *, resolution_id: str, admin_id: int) -> dict:
    resolution = session.scalar(select(RoadResolution).where(RoadResolution.id == resolution_id).with_for_update())
    if resolution is None:
        _error(404, "Resolution request not found.", "ROAD_RESOLUTION_NOT_FOUND")
    if resolution.status == "APPROVED":
        return {"resolutionId": resolution.id, "status": resolution.status, "roundId": resolution.round_id}
    if resolution.status != "PENDING" or resolution.requested_by == admin_id:
        _error(409, "A different administrator must approve this pending resolution.", "ROAD_SECOND_APPROVAL_REQUIRED")
    row = session.scalar(_round_query(resolution.round_id, lock=True))
    if row is None or row.status != "REVIEW_REQUIRED" or not row.wallet_hold_id:
        _error(409, "The reviewed round or its hold is unavailable.", "ROAD_HOLD_NOT_ACTIVE")
    bet = session.scalar(select(Bet).where(Bet.id == row.bet_id).with_for_update()
        .execution_options(populate_existing=True)) if row.bet_id else None
    if bet is None or bet.user_id != row.user_id or bet.status != "PENDING":
        _error(409, "The reviewed round's bet record is unavailable or inconsistent.", "ROAD_BET_INCONSISTENT")
    holds = _locked_stake_holds(session, row)
    if not holds:
        _error(409, "The reviewed round no longer has an active wallet hold.", "ROAD_HOLD_NOT_ACTIVE")
    _finish_stake(session, row, holds, release="admin-refund")
    row.status, row.result_reason = "REFUNDED", "ADMIN_APPROVED_REFUND"
    row.refund_minor, row.gross_paid_minor, row.net_result_minor = int(row.stake_minor), 0, 0
    row.version, row.settled_at = row.version + 1, _utcnow()
    _action(session, row, action="ADMIN_REFUND", outcome="REFUNDED")
    bet.status, bet.result, bet.refund_amount = "CANCELLED", "ADMIN_APPROVED_REFUND", Decimal(row.stake_minor) / 100
    bet.actual_profit_loss, bet.settled_at = Decimal("0"), row.settled_at
    resolution.status, resolution.approved_by, resolution.approved_at = "APPROVED", admin_id, _utcnow()
    session.add(AuditLog(admin_id=admin_id, action="ROAD_REFUND_APPROVED", target_type="ROAD_ROUND",
        target_id=row.id, details=f"resolution={resolution.id}; requested_by={resolution.requested_by}"))
    _event(session, row, wallet_changed=True)
    session.commit()
    return {"resolutionId": resolution.id, "status": resolution.status, "round": _snapshot(session, row)}
