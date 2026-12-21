"""Road Crossing arcade sessions. Free rounds never reserve or settle wallet funds."""
from __future__ import annotations

import base64
import logging
import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.models.road_crossing import RoadAction, RoadRound
from app.models.user import User
from app.services.road_crossing_rng import create_commitment, create_free_result_receipt, decrypt_seed, lane_result, verify_receipt
from app.services.road_crossing_rules import FREE_RULESET_ID, FREE_TERMS, public_terms, valid_free_ruleset
from app.services.road_crossing_service import (COMMITMENT_TTL, HARD_ROUND_TTL, ROUND_TTL, _action, _active,
    _error, _event, _replay_actions, _round_query, _utcnow, current_round, ensure_free_ruleset, FreeRoadRulesetMismatch)

logger = logging.getLogger(__name__)


def _free_ruleset(session: Session):
    try:
        return ensure_free_ruleset(session)
    except FreeRoadRulesetMismatch:
        _error(503, 'Free Play ruleset validation failed. Please contact support.', 'ROAD_FREE_RULESET_INVALID')


def free_snapshot(row: RoadRound) -> dict:
    actions = []
    if row.status == 'COMMITTED' and settings.ROAD_CROSSING_FREE_PLAY_ENABLED:
        actions = ['PLAY']
    elif row.status == 'ACTIVE':
        actions = ['ADVANCE', 'STOP'] if settings.ROAD_CROSSING_FREE_PLAY_ENABLED else ['STOP']
    return {
        'mode': 'FREE_PLAY', 'roundId': row.id, 'version': row.version, 'status': row.status,
        'reason': row.result_reason, 'rulesetId': row.ruleset_id, 'rulesHash': row.ruleset.rules_hash,
        'difficulty': 'free', 'currency': None, 'stakeMinor': None, 'multipliersBps': [],
        'laneScores': row.ruleset.terms['lane_scores'], 'score': row.last_safe_lane,
        'lastSafeLane': row.last_safe_lane, 'attemptedLane': row.attempted_lane,
        'currentMultiplierBps': None, 'nextMultiplierBps': None, 'cashoutMinor': None,
        'grossPaidMinor': None, 'refundMinor': None, 'netMinor': None,
        'availableActions': actions, 'serverTime': _utcnow().isoformat() + 'Z',
        'expiresAt': row.expires_at.isoformat() + 'Z' if row.expires_at else None,
        'settledAt': row.settled_at.isoformat() + 'Z' if row.settled_at else None,
        'availableCashMinor': None, 'walletVersion': None,
    }


def config_view(session: Session) -> dict:
    rules = _free_ruleset(session)
    enabled = settings.ROAD_CROSSING_FREE_PLAY_ENABLED
    return {'gameId': 'road_crossing', 'mode': 'FREE_PLAY', 'currency': None, 'available': enabled,
        'freePlayEnabled': enabled, 'wageringEnabled': False, 'availabilityReason': None if enabled else 'Free play is unavailable.',
        'serverTime': _utcnow().isoformat() + 'Z', 'ruleset': {'id': rules.id, 'hash': rules.rules_hash,
            'approvalStatus': 'FREE_PLAY', **public_terms(FREE_TERMS)}}


def state_view(session: Session, user_id: int) -> dict:
    _free_ruleset(session)
    active = current_round(session, user_id)
    blocked = active is not None and active.ruleset_id != FREE_RULESET_ID
    recent = session.scalars(select(RoadRound).options(selectinload(RoadRound.ruleset)).where(
        RoadRound.user_id == user_id, RoadRound.ruleset_id == FREE_RULESET_ID,
        RoadRound.accepted_at.is_not(None)).order_by(RoadRound.created_at.desc(), RoadRound.id.desc()).limit(10)).all()
    best = session.scalar(select(func.max(RoadRound.last_safe_lane)).where(RoadRound.user_id == user_id,
        RoadRound.ruleset_id == FREE_RULESET_ID, RoadRound.status.in_(("FINISHED", "LOST")))) or 0
    enabled = settings.ROAD_CROSSING_FREE_PLAY_ENABLED and not blocked
    return {'gameId': 'road_crossing', 'mode': 'FREE_PLAY', 'freePlayEnabled': enabled, 'wageringEnabled': False,
        'availabilityReason': 'Resolve the previous round before starting free play.' if blocked else None,
        'currency': None, 'cashBalanceMinor': None, 'walletVersion': None, 'bestScore': best,
        'activeMode': ('PAY' if blocked else 'FREE_PLAY') if active else None,
        'serverTime': _utcnow().isoformat() + 'Z', 'activeRound': free_snapshot(active) if active and not blocked else None,
        'recentRounds': [free_snapshot(row) for row in recent]}


def _available() -> None:
    if not settings.ROAD_CROSSING_FREE_PLAY_ENABLED:
        _error(503, 'Free play is unavailable.', 'ROAD_FREE_PLAY_DISABLED')


def _assert_free(row: RoadRound) -> None:
    if (row.ruleset_id != FREE_RULESET_ID or row.stake_minor is not None or row.bet_id is not None
            or row.wallet_hold_id is not None or row.gross_offered_minor is not None or row.gross_paid_minor is not None
            or row.net_result_minor is not None or row.refund_minor != 0
            or not valid_free_ruleset(row.ruleset)):
        _error(409, 'The arcade round has inconsistent data.', 'ROAD_FREE_ROUND_INVALID')


def _owned(session: Session, user_id: int, round_id: str) -> RoadRound:
    row = session.scalar(_round_query(round_id, user_id, lock=True))
    if row is None or row.ruleset_id != FREE_RULESET_ID:
        _error(404, 'Free-play round not found.', 'ROAD_ROUND_NOT_FOUND')
    _assert_free(row)
    return row


def commitment(session: Session, user_id: int) -> dict:
    _available()
    rules = _free_ruleset(session)
    session.execute(select(User.id).where(User.id == user_id).with_for_update()).scalar_one()
    current = _active(session, user_id)
    if current and current.ruleset_id != FREE_RULESET_ID:
        _error(409, 'Resolve the previous round before starting free play.', 'ROAD_ACTIVE_ROUND')
    if current:
        current = _owned(session, user_id, current.id)
        expire_free_round(session, current)
        if current.status in {'ACTIVE', 'REVIEW_REQUIRED'}:
            _error(409, 'Finish the current arcade round first.', 'ROAD_ACTIVE_ROUND')
        if current.status == 'COMMITTED':
            return _commitment_view(current)
        session.flush()
    round_id, nonce = str(uuid.uuid4()), str(uuid.uuid4())
    digest, receipt, encrypted, iv = create_commitment(round_id, rules.rules_hash, nonce)
    row = RoadRound(id=round_id, user_id=user_id, ruleset_id=rules.id, status='COMMITTED', version=0,
        nonce=nonce, commitment_hash=digest, commitment_receipt=receipt, encrypted_server_seed=encrypted,
        server_seed_iv=iv, created_at=_utcnow(), expires_at=_utcnow() + COMMITMENT_TTL)
    session.add(row)
    session.flush()
    return _commitment_view(row)


def _commitment_view(row: RoadRound) -> dict:
    return {'roundId': row.id, 'version': row.version, 'rulesetId': row.ruleset_id,
        'rulesHash': row.ruleset.rules_hash, 'nonce': row.nonce, 'commitment': row.commitment_hash,
        'commitmentReceipt': row.commitment_receipt, 'expiresAt': row.expires_at.isoformat() + 'Z'}


def play(session: Session, user_id: int, round_id: str, expected_version: int, rules_hash: str, client_seed: str) -> dict:
    _available()
    row = _owned(session, user_id, round_id)
    if row.status != 'COMMITTED' or row.version != expected_version or rules_hash != row.ruleset.rules_hash:
        _error(409, 'The arcade round changed. Refresh before playing.', 'ROAD_VERSION_CONFLICT')
    if row.expires_at is None or row.expires_at <= _utcnow():
        _error(409, 'The commitment expired. Start again.', 'ROAD_COMMITMENT_EXPIRED')
    if not 16 <= len(client_seed) <= 128 or not client_seed.isascii() or not all(c.isalnum() or c in '_-' for c in client_seed):
        _error(422, 'The round seed is invalid.', 'ROAD_INVALID_CLIENT_SEED')
    row.status, row.version, row.client_seed = 'ACTIVE', row.version + 1, client_seed
    row.accepted_at = _utcnow()
    row.expires_at, row.hard_expires_at = row.accepted_at + ROUND_TTL, row.accepted_at + HARD_ROUND_TTL
    _action(session, row, action='PLAY')
    _event(session, row)
    return free_snapshot(row)


def _finish(session: Session, row: RoadRound, *, status: str, reason: str, action: str, lane: int | None = None,
            digest: str | None = None) -> None:
    _assert_free(row)
    row.status, row.result_reason, row.version, row.settled_at = status, reason, row.version + 1, _utcnow()
    outcome = 'COLLISION' if status == 'LOST' else 'FINISH' if action == 'FINISH' else 'FINISHED'
    final = _action(session, row, action=action, outcome=outcome, lane=lane, digest=digest)
    actions = list(session.scalars(select(RoadAction).where(RoadAction.round_id == row.id).order_by(RoadAction.version)))
    try:
        _replay_actions(decrypt_seed(row), row, actions)
        receipt = create_free_result_receipt(row, actions, status)
        verify_receipt(receipt)
        row.receipt = receipt
        row.encrypted_server_seed = None
        row.server_seed_iv = None
    except Exception:
        logger.exception('road.free.proof_failed round_id=%s', row.id)
        row.status, row.result_reason = 'EXPIRED', 'PROOF_INVALID'
        final.action, final.outcome = 'REVIEW', 'PROOF_INVALID'
    _event(session, row)


def expire_free_round(session: Session, row: RoadRound) -> RoadRound:
    _assert_free(row)
    if not row.expires_at or row.expires_at > _utcnow():
        return row
    if row.status == 'COMMITTED':
        row.status, row.result_reason, row.version = 'EXPIRED', 'COMMITMENT_EXPIRED', row.version + 1
        row.encrypted_server_seed = None
        row.server_seed_iv = None
    elif row.status == 'ACTIVE':
        _finish(session, row, status='FINISHED', reason='TIMEOUT', action='TIMEOUT')
    return row


def advance(session: Session, user_id: int, round_id: str, expected_version: int) -> dict:
    row = expire_free_round(session, _owned(session, user_id, round_id))
    if row.status != 'ACTIVE':
        return free_snapshot(row)
    if row.version != expected_version:
        _error(409, 'The arcade round changed. Review the current lane.', 'ROAD_VERSION_CONFLICT')
    _available()
    lane = row.last_safe_lane + 1
    thresholds = row.ruleset.terms['survival_thresholds']
    scale = row.ruleset.terms['probability_scale']
    if lane > len(thresholds):
        _error(409, 'The finish is already resolved.', 'ROAD_ROUND_FINISHED')
    try:
        seed = decrypt_seed(row)
    except Exception:
        logger.exception('road.free.seed_failed round_id=%s', row.id)
        row.status, row.result_reason, row.version, row.settled_at = 'EXPIRED', 'SEED_UNAVAILABLE', row.version + 1, _utcnow()
        _action(session, row, action='REVIEW', outcome='SEED_UNAVAILABLE')
        _event(session, row)
        return free_snapshot(row)
    safe, digest = lane_result(seed, row.id, row.nonce, row.client_seed, row.ruleset.rules_hash, lane,
        scale if lane == 1 else thresholds[lane - 2], thresholds[lane - 1], scale)
    row.attempted_lane = lane
    if not safe:
        _finish(session, row, status='LOST', reason='COLLISION', action='ADVANCE', lane=lane, digest=digest)
    else:
        row.last_safe_lane = lane
        if lane == len(thresholds):
            _finish(session, row, status='FINISHED', reason='FINISH', action='FINISH', lane=lane, digest=digest)
        else:
            row.version += 1
            row.expires_at = min(_utcnow() + ROUND_TTL, row.hard_expires_at)
            _action(session, row, action='ADVANCE', outcome='SAFE', lane=lane, digest=digest)
            _event(session, row)
    return free_snapshot(row)


def stop(session: Session, user_id: int, round_id: str, expected_version: int) -> dict:
    row = expire_free_round(session, _owned(session, user_id, round_id))
    if row.status != 'ACTIVE':
        return free_snapshot(row)
    if row.version != expected_version:
        _error(409, 'The arcade round changed. Review the current lane.', 'ROAD_VERSION_CONFLICT')
    _finish(session, row, status='FINISHED', reason='PLAYER_STOPPED', action='RETURN')
    return free_snapshot(row)


def history(session: Session, user_id: int, cursor: str | None, limit: int) -> dict:
    query = select(RoadRound).options(selectinload(RoadRound.ruleset)).where(RoadRound.user_id == user_id,
        RoadRound.ruleset_id == FREE_RULESET_ID, RoadRound.accepted_at.is_not(None)).order_by(RoadRound.created_at.desc(), RoadRound.id.desc())
    if cursor:
        try:
            decoded = base64.urlsafe_b64decode(cursor + '=' * (-len(cursor) % 4)).decode('ascii')
            stamp, identifier = decoded.split('|', 1)
            parsed = datetime.fromisoformat(stamp)
            uuid.UUID(identifier)
        except (ValueError, UnicodeError):
            _error(422, 'Invalid history cursor.', 'ROAD_INVALID_CURSOR')
        query = query.where((RoadRound.created_at < parsed) | ((RoadRound.created_at == parsed) & (RoadRound.id < identifier)))
    rows = list(session.scalars(query.limit(limit + 1)))
    more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = None
    if more:
        raw = f'{rows[-1].created_at.isoformat()}|{rows[-1].id}'.encode('ascii')
        next_cursor = base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=')
    return {'items': [free_snapshot(row) for row in rows], 'nextCursor': next_cursor, 'hasMore': more}
