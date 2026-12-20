from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from functools import lru_cache
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.exceptions import InvalidSignature
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.exceptions import AppException
from app.models.mini_roulette import MiniRouletteBet, MiniRouletteRound, MiniRouletteRoundResolution
from app.models.wallet import Wallet, WalletEntryType, WalletHold
from app.repositories.outbox import add_outbox_event, producer_enabled
from app.services.mini_roulette_rules import CONFIG, CONFIG_HASH, MAX_BET_MINOR, MIN_BET_MINOR, POSITIONS, payout_minor, validate_bets
from app.services.wallet_ledger_service import WalletLedgerService

logger = logging.getLogger("sat_gaming.mini_roulette")
_TIMEOUT = httpx.Timeout(3.0, connect=1.0)
_RNG_CLIENT = httpx.Client(timeout=_TIMEOUT)
_READINESS_TTL = 5.0
_readiness_lock = threading.Lock()
_readiness: tuple[tuple, float, str | None] | None = None


class RngRejectedRequest(Exception):
    """The RNG service rejected an accepted round permanently; require operator review."""


def _canonical_public_key(value: str) -> tuple[bytes, str]:
    raw = base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)
    if len(raw) != 32:
        raise ValueError("Invalid Ed25519 public key")
    return raw, base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


@lru_cache(maxsize=8)
def _log_missing_rng_settings(missing: tuple[str, ...]) -> None:
    logger.warning("mini_roulette.rng_config_missing settings=%s", ",".join(missing))


def wagering_unavailable_reason() -> str | None:
    global _readiness
    if not settings.MINI_ROULETTE_WAGERING_ENABLED:
        return "Mini Roulette wagering is paused."
    url = settings.MINI_ROULETTE_RNG_URL
    token = settings.MINI_ROULETTE_RNG_SERVICE_TOKEN
    raw_key = settings.MINI_ROULETTE_RNG_PUBLIC_KEY
    missing = tuple(name for name, value in (
        ("MINI_ROULETTE_RNG_URL", url),
        ("MINI_ROULETTE_RNG_SERVICE_TOKEN", token.get_secret_value() if token else None),
        ("MINI_ROULETTE_RNG_PUBLIC_KEY", raw_key),
    ) if not value)
    if missing:
        _log_missing_rng_settings(missing)
        return "Mini Roulette is unavailable until its private RNG service is configured."
    try:
        endpoint = urlsplit(url)
        _, public_key = _canonical_public_key(raw_key)
        private_render = endpoint.scheme == "http" and endpoint.hostname == "sat-mini-roulette-rng"
        if (not endpoint.hostname or endpoint.scheme not in {"http", "https"}
                or endpoint.username or endpoint.password or endpoint.query or endpoint.fragment):
            raise ValueError("Invalid RNG URL")
        if settings.ENVIRONMENT.lower() == "production":
            if (endpoint.scheme != "https" and not private_render) or len(token.get_secret_value()) < 32:
                raise ValueError("Invalid production RNG configuration")
    except (ValueError, TypeError):
        return "Mini Roulette private RNG configuration is invalid."

    # Cache only readiness, never game results. Both public status endpoints and
    # new bets use the same authenticated, pinned RNG availability check.
    identity = (url, token, public_key)
    with _readiness_lock:
        if _readiness and _readiness[0] == identity and time.monotonic() < _readiness[1]:
            return _readiness[2]
        reason = None
        try:
            base = url.rstrip("/")
            keys = _RNG_CLIENT.get(base + "/internal/v1/rng/keys", headers={
                "Authorization": f"Bearer {token.get_secret_value()}"})
            if keys.status_code in {401, 403}:
                reason = "Mini Roulette private RNG service credentials were rejected."
            else:
                keys.raise_for_status()
                advertised = keys.json()
                expected_id = hashlib.sha256(public_key.encode("ascii")).hexdigest()[:16]
                if (advertised.get("algorithm") != "Ed25519" or advertised.get("public_key") != public_key
                        or advertised.get("key_id") != expected_id):
                    reason = "Mini Roulette private RNG signing key does not match its configured public key."
                else:
                    health = _RNG_CLIENT.get(base + "/health")
                    health.raise_for_status()
                    if health.json().get("status") != "ok":
                        reason = "Mini Roulette private RNG store is unavailable."
        except (httpx.HTTPError, ValueError, AttributeError) as exc:
            logger.warning("mini_roulette.rng_readiness_failed error=%s", type(exc).__name__)
            reason = "Mini Roulette private RNG service is temporarily unavailable."
        _readiness = (identity, time.monotonic() + _READINESS_TTL, reason)
        return reason


def require_wagering() -> None:
    reason = wagering_unavailable_reason()
    if reason:
        raise AppException(status=503, message=reason, message_code="MR_WAGERING_PAUSED")


def _money_minor(value: int) -> Decimal:
    return (Decimal(value) / Decimal(100)).quantize(Decimal("0.01"))


def _canonical(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def _rng_call(path: str, payload: dict | None = None) -> dict:
    global _readiness
    if not settings.MINI_ROULETTE_RNG_URL or not settings.MINI_ROULETTE_RNG_SERVICE_TOKEN:
        raise AppException(status=503, message="Mini Roulette outcome service is not configured.", message_code="MR_RNG_UNAVAILABLE")
    url = settings.MINI_ROULETTE_RNG_URL.rstrip("/") + "/internal/v1/rng/" + path.lstrip("/")
    try:
        response = _RNG_CLIENT.post(url, json=payload,
            headers={"Authorization": f"Bearer {settings.MINI_ROULETTE_RNG_SERVICE_TOKEN.get_secret_value()}"})
        if response.status_code in {404, 409, 422}:
            raise RngRejectedRequest(f"RNG service rejected request ({response.status_code})")
        response.raise_for_status()
        value = response.json()
        if not isinstance(value, dict):
            raise ValueError("Invalid RNG response")
        return value
    except AppException:
        raise
    except RngRejectedRequest:
        raise
    except Exception as exc:
        with _readiness_lock:
            _readiness = None
        logger.warning("mini_roulette.rng_request_failed path=%s error=%s", path, type(exc).__name__)
        raise AppException(status=503, message="The roulette result is being recovered. Check the round status.",
                           message_code="MR_RNG_PENDING") from exc


def _verify_signed(receipt: dict) -> dict:
    if not isinstance(receipt, dict) or not settings.MINI_ROULETTE_RNG_PUBLIC_KEY:
        raise ValueError("Missing pinned RNG signing key")
    signature = receipt.get("signature")
    signed_key_id = receipt.get("key_id")
    body = {key: value for key, value in receipt.items() if key not in {"signature", "key_id"}}
    public, canonical_key = _canonical_public_key(settings.MINI_ROULETTE_RNG_PUBLIC_KEY)
    key_id = hashlib.sha256(canonical_key.encode()).hexdigest()[:16]
    if signed_key_id != key_id:
        raise ValueError("Unrecognized RNG signing key")
    signature_bytes = base64.urlsafe_b64decode(str(signature) + "=" * (-len(str(signature)) % 4))
    Ed25519PublicKey.from_public_bytes(public).verify(signature_bytes, _canonical(body))
    return body


def _verify_draw(round_record: MiniRouletteRound, receipt: dict) -> dict:
    body = _verify_signed(receipt)
    seed_hex = body.get("server_seed")
    number_value = body.get("number")
    nonce_value = body.get("nonce")
    if not isinstance(seed_hex, str) or len(seed_hex) != 64:
        raise ValueError("RNG receipt has an invalid server seed")
    if isinstance(number_value, bool) or not isinstance(number_value, int) or not 1 <= number_value <= 12:
        raise ValueError("RNG receipt has an invalid wheel result")
    if isinstance(nonce_value, bool) or not isinstance(nonce_value, int) or nonce_value < 0:
        raise ValueError("RNG receipt has an invalid nonce")
    if not isinstance(body.get("draw_digest"), str) or len(body["draw_digest"]) != 64:
        raise ValueError("RNG receipt has an invalid draw digest")
    if (body.get("round_id") != round_record.id or body.get("commitment_id") != round_record.commitment_id
            or body.get("server_seed_hash") != round_record.commitment_hash
            or body.get("client_seed") != round_record.client_seed
            or body.get("nonce") != round_record.nonce or body.get("config_hash") != round_record.config_hash
            or body.get("protocol_version") != "v1"):
        raise ValueError("RNG receipt does not match the accepted spin")
    seed = bytes.fromhex(seed_hex)
    if not hmac.compare_digest(hashlib.sha256(seed).hexdigest(), round_record.commitment_hash):
        raise ValueError("RNG commitment verification failed")
    message = f"sat-mini-roulette-v1:v1:{round_record.id}:{round_record.client_seed}:{body['nonce']}:".encode()
    ceiling = (1 << 32) - ((1 << 32) % 12)
    counter = 0
    while True:
        block = hmac.new(seed, message + counter.to_bytes(8, "big"), hashlib.sha256).digest()
        word = int.from_bytes(block[:4], "big")
        if word < ceiling:
            number = word % 12 + 1
            break
        counter += 1
    if number != number_value or block.hex() != body.get("draw_digest"):
        raise ValueError("RNG result did not match independent verification")
    try:
        datetime.fromisoformat(str(body["finalized_at"]).replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("RNG receipt has an invalid finalization time") from exc
    return body


def create_commitment(session: Session, *, user_id: int, idempotency_key: str) -> dict:
    idempotency_key = idempotency_key.strip()
    if not 1 <= len(idempotency_key) <= 128:
        raise AppException(status=400, message="A valid Idempotency-Key is required.", message_code="ERR_IDEMPOTENCY_KEY")
    existing = session.scalar(select(MiniRouletteRound).where(
        MiniRouletteRound.user_id == user_id,
        MiniRouletteRound.commitment_idempotency_key == idempotency_key)
        .with_for_update().execution_options(populate_existing=True))
    if existing:
        if existing.status == "COMMITTED" and (not existing.commitment_expires_at or existing.commitment_expires_at <= datetime.utcnow()):
            existing.status = "EXPIRED"
            session.commit()
        return round_view(existing)
    current = session.scalar(select(MiniRouletteRound).where(
        MiniRouletteRound.user_id == user_id,
        MiniRouletteRound.status.in_(("COMMITTED", "ACCEPTED", "REVIEW_REQUIRED")))
        .with_for_update().execution_options(populate_existing=True))
    now = datetime.utcnow()
    if current:
        if current.status == "COMMITTED" and (not current.commitment_expires_at or current.commitment_expires_at <= now):
            current.status = "EXPIRED"
            session.commit()
        else:
            return commitment_view(current) if current.status == "COMMITTED" else round_view(current)
    round_id = str(uuid.uuid4())
    try:
        receipt = _rng_call("commitments", {"round_id": round_id, "protocol_version": "v1"})
    except RngRejectedRequest as exc:
        raise AppException(status=503, message="Roulette commitment service rejected the request.",
                           message_code="MR_RNG_UNAVAILABLE") from exc
    try:
        commitment = _verify_signed(receipt)
        committed_hash = commitment.get("server_seed_hash", "")
        if (commitment.get("round_id") != round_id or len(committed_hash) != 64
                or any(char not in "0123456789abcdef" for char in committed_hash)
                or isinstance(commitment.get("nonce"), bool) or not isinstance(commitment.get("nonce"), int)
                or commitment["nonce"] < 0):
            raise ValueError("Malformed commitment receipt")
        row = MiniRouletteRound(user_id=user_id, id=round_id,
            commitment_id=commitment["commitment_id"], commitment_hash=commitment["server_seed_hash"],
            commitment_receipt=receipt, nonce=commitment["nonce"],
            commitment_idempotency_key=idempotency_key, request_hash=hashlib.sha256(_canonical(CONFIG)).hexdigest(),
            status="COMMITTED", currency="INR", config_version=1, config_hash=CONFIG_HASH,
            commitment_expires_at=now + timedelta(minutes=15))
        session.add(row)
        session.commit()
        return commitment_view(row)
    except AppException:
        session.rollback()
        raise
    except Exception as exc:
        session.rollback()
        # A retried request racing the insert returns the winning database row.
        existing = session.scalar(select(MiniRouletteRound).where(
            MiniRouletteRound.user_id == user_id,
            MiniRouletteRound.commitment_idempotency_key == idempotency_key))
        if existing:
            return round_view(existing)
        active = session.scalar(select(MiniRouletteRound).where(
            MiniRouletteRound.user_id == user_id,
            MiniRouletteRound.status.in_(("COMMITTED", "ACCEPTED", "REVIEW_REQUIRED"))).order_by(
                MiniRouletteRound.created_at.desc()))
        if active:
            return round_view(active)
        logger.exception("mini_roulette.commitment_invalid user_id=%s", user_id)
        raise AppException(status=503, message="Roulette fairness verification is unavailable.",
                           message_code="MR_RNG_UNVERIFIED") from exc


def commitment_view(row: MiniRouletteRound) -> dict:
    return {"roundId": row.id, "commitmentId": row.commitment_id, "commitment": row.commitment_hash,
            "commitmentProof": row.commitment_receipt, "nonce": row.nonce,
            "configVersion": row.config_version, "configHash": row.config_hash,
            "expiresAt": row.commitment_expires_at.replace(tzinfo=timezone.utc).isoformat() if row.commitment_expires_at else None,
            "serverTime": datetime.now(timezone.utc).isoformat(),
            "status": row.status}


def round_view(row: MiniRouletteRound) -> dict:
    if row.status == "COMMITTED":
        return commitment_view(row)
    result = {"roundId": row.id, "status": row.status, "currency": "INR", "totalStakeMinor": row.total_stake_minor,
        "totalStake": f"{_money_minor(row.total_stake_minor):.2f}", "winningNumber": row.winning_number,
        "colour": ("red" if row.winning_number in {1, 3, 5, 8, 10, 12} else "black") if row.winning_number else None,
        "grossPayoutMinor": row.gross_payout_minor, "grossPayout": f"{_money_minor(row.gross_payout_minor):.2f}",
        "netResultMinor": row.net_result_minor, "commitment": row.commitment_hash,
        "commitmentProof": row.commitment_receipt, "nonce": row.nonce,
        "commitmentId": row.commitment_id, "acceptedAt": row.accepted_at.isoformat() if row.accepted_at else None,
        "settledAt": row.settled_at.isoformat() if row.settled_at else None,
        "bets": [{"positionId": bet.position_id, "betType": bet.bet_type, "numbers": bet.covered_numbers,
                  "stakeMinor": bet.stake_minor, "stake": f"{_money_minor(bet.stake_minor):.2f}",
                  "won": bet.is_winner, "payoutMinor": bet.payout_minor,
                  "payout": f"{_money_minor(bet.payout_minor):.2f}"} for bet in row.bets]}
    if row.status == "SETTLED" and row.rng_receipt:
        result["proof"] = row.rng_receipt
    return result


def settle_accepted_round(round_id: str, session: Session) -> MiniRouletteRound | None:
    # Do not hold financial database locks during the private RNG network request.
    source = session.get(MiniRouletteRound, round_id)
    if source is None or source.status == "SETTLED":
        return source
    if source.status != "ACCEPTED" or not source.client_seed:
        return source
    try:
        receipt = _rng_call("draws", {"commitment_id": source.commitment_id, "round_id": source.id,
            "client_seed": source.client_seed, "config_hash": source.config_hash})
        proof = _verify_draw(source, receipt)
        number = int(proof["number"])
        payout = sum(payout_minor({"covered_numbers": bet.covered_numbers, "stake_minor": bet.stake_minor,
                    "multiplier_milli": bet.multiplier_milli}, number) for bet in source.bets)
    except (ValueError, InvalidSignature, RngRejectedRequest) as exc:
        logger.error("mini_roulette.draw_verification_failed round_id=%s error=%s", round_id, type(exc).__name__)
        session.rollback()
        locked = session.scalar(select(MiniRouletteRound).where(MiniRouletteRound.id == round_id)
                                .with_for_update().execution_options(populate_existing=True))
        if locked is not None and locked.status == "ACCEPTED":
            locked.status = "REVIEW_REQUIRED"
            session.commit()
            return locked
        return locked
    except Exception as exc:
        logger.warning("mini_roulette.draw_pending round_id=%s error=%s", round_id, type(exc).__name__)
        return None
    locked = session.scalar(select(MiniRouletteRound).where(MiniRouletteRound.id == round_id)
                            .with_for_update().execution_options(populate_existing=True))
    if locked is None or locked.status == "SETTLED":
        return locked
    if locked.status != "ACCEPTED":
        return locked
    for bet in sorted(locked.bets, key=lambda item: item.id):
        bet.is_winner = number in bet.covered_numbers
        bet.payout_minor = payout_minor({"covered_numbers": bet.covered_numbers, "stake_minor": bet.stake_minor,
            "multiplier_milli": bet.multiplier_milli}, number)
    hold = session.scalar(select(WalletHold).where(WalletHold.id == locked.wallet_hold_id)
                          .with_for_update().execution_options(populate_existing=True))
    if hold is None:
        locked.status = "REVIEW_REQUIRED"
        session.commit()
        return locked
    WalletLedgerService.lock_for_user(session, locked.user_id)
    WalletLedgerService.settle(session, hold.id, f"mini-roulette:{round_id}:settle",
        as_payout=payout > 0, payout_field="cash_balance", payout_amount=_money_minor(payout) if payout else None,
        settle_amount=_money_minor(locked.total_stake_minor), entry_type=WalletEntryType.MINI_ROULETTE_SETTLE.value)
    locked.winning_number, locked.gross_payout_minor = number, payout
    locked.net_result_minor = payout - locked.total_stake_minor
    locked.rng_receipt = receipt
    locked.drawn_at = datetime.fromisoformat(proof["finalized_at"].replace("Z", "+00:00")).replace(tzinfo=None)
    locked.settled_at, locked.status = datetime.utcnow(), "SETTLED"
    if producer_enabled("MINI_ROULETTE_SETTLEMENT"):
        wallet = session.scalar(select(Wallet).where(Wallet.id == hold.wallet_id))
        add_outbox_event(session, aggregate_type="mini_roulette_round", aggregate_id=locked.id,
            event_type="MINI_ROULETTE_RESULT", dedup_key=f"mini-roulette:{locked.id}:result",
            payload={"userId": locked.user_id, "message": {"type": "MR_ROUND_SETTLED", "data": round_view(locked)}})
        if wallet:
            add_outbox_event(session, aggregate_type="mini_roulette_round", aggregate_id=locked.id,
                event_type="MINI_ROULETTE_WALLET", dedup_key=f"mini-roulette:{locked.id}:wallet",
                payload={"userId": locked.user_id, "message": {"code": "UPD_BALANCE", "data": {
                    "cash": float(wallet.cash_balance), "bonus": float(wallet.bonus_balance),
                    "balance": float(wallet.total_balance), "wagerReq": float(wallet.wager_requirement),
                    "version": wallet.balance_version}}})
    session.commit()
    return locked


def submit_spin(session: Session, *, user_id: int, round_id: str, commitment_id: str,
                client_seed: str, bets: list[dict], idempotency_key: str) -> dict:
    idempotency_key = idempotency_key.strip()
    if not 1 <= len(idempotency_key) <= 128:
        raise AppException(status=400, message="A valid Idempotency-Key is required.", message_code="ERR_IDEMPOTENCY_KEY")
    try:
        normalized, total_minor = validate_bets(bets)
    except (ValueError, TypeError) as exc:
        raise AppException(status=422, message=str(exc), message_code="MR_INVALID_BET") from exc
    if not 16 <= len(client_seed) <= 128 or not client_seed.isascii() or not all(ch.isalnum() or ch in "_-" for ch in client_seed):
        raise AppException(status=422, message="A valid client seed is required.", message_code="MR_INVALID_CLIENT_SEED")
    request = {"round_id": round_id, "commitment_id": commitment_id, "client_seed": client_seed, "bets": normalized}
    request_hash = hashlib.sha256(_canonical(request)).hexdigest()
    existing = session.scalar(select(MiniRouletteRound).where(
        MiniRouletteRound.user_id == user_id, MiniRouletteRound.idempotency_key == idempotency_key))
    if existing:
        if existing.request_hash != request_hash:
            raise AppException(status=409, message="Idempotency key was used with different spin data.",
                               message_code="ERR_IDEMPOTENCY_CONFLICT")
        if existing.status == "ACCEPTED":
            settle_accepted_round(existing.id, session)
            session.refresh(existing)
        return round_view(existing)
    # Probe availability before taking the round or wallet lock. Idempotent
    # retries of a previously accepted spin remain recoverable even if paused.
    unavailable = wagering_unavailable_reason()
    row = session.scalar(select(MiniRouletteRound).where(
        MiniRouletteRound.id == round_id, MiniRouletteRound.user_id == user_id)
        .with_for_update().execution_options(populate_existing=True))
    if row is None or row.commitment_id != commitment_id:
        raise AppException(status=404, message="Roulette commitment not found.", message_code="MR_COMMITMENT_NOT_FOUND")
    if row.idempotency_key == idempotency_key:
        if row.request_hash != request_hash:
            raise AppException(status=409, message="Idempotency key was used with different spin data.",
                               message_code="ERR_IDEMPOTENCY_CONFLICT")
        if row.status == "ACCEPTED":
            session.commit()  # Release the round lock before the RNG network request.
            settle_accepted_round(row.id, session)
            session.expire_all()
            row = session.get(MiniRouletteRound, row.id)
        return round_view(row)
    if unavailable:
        raise AppException(status=503, message=unavailable, message_code="MR_WAGERING_PAUSED")
    if row.status != "COMMITTED":
        raise AppException(status=409, message="Roulette commitment has expired. Request another spin.", message_code="MR_COMMITMENT_EXPIRED")
    if not row.commitment_expires_at or row.commitment_expires_at <= datetime.utcnow():
        row.status = "EXPIRED"
        session.commit()
        raise AppException(status=409, message="Roulette commitment has expired. Request another spin.", message_code="MR_COMMITMENT_EXPIRED")
    if row.config_hash != CONFIG_HASH:
        row.status = "EXPIRED"
        session.commit()
        raise AppException(status=409, message="Roulette rules have changed. Prepare a new spin.", message_code="MR_COMMITMENT_EXPIRED")
    # Authentication preloads the wallet. Refresh its values under the ledger
    # lock before checking funds or reserving a new stake.
    wallet_id = WalletLedgerService.lock_for_user(session, user_id).id
    hold_result = WalletLedgerService.hold(session, wallet_id,
        _money_minor(total_minor), f"mini-roulette:{round_id}:reserve", reference_type="MINI_ROULETTE",
        reference_id=round_id, reserve_entry_type=WalletEntryType.MINI_ROULETTE_RESERVE.value)
    hold_id = hold_result["hold_id"]
    row.wallet_hold_id, row.idempotency_key, row.request_hash = hold_id, idempotency_key, request_hash
    row.layout_hash, row.client_seed = request_hash, client_seed
    row.total_stake_minor = total_minor
    row.status, row.accepted_at = "ACCEPTED", datetime.utcnow()
    for item in normalized:
        session.add(MiniRouletteBet(round_id=row.id, position_id=item["position_id"], bet_type=item["bet_type"],
            covered_numbers=item["covered_numbers"], stake_minor=item["stake_minor"],
            multiplier_milli=item["multiplier_milli"]))
    session.commit()
    resolved = settle_accepted_round(row.id, session)
    session.expire_all()
    final = session.get(MiniRouletteRound, round_id)
    return round_view(final if final is not None else resolved or row)


def refund_reviewed_round(session: Session, *, round_id: str, operator_user_id: int,
                          reason: str, idempotency_key: str) -> MiniRouletteRound:
    reason = reason.strip()
    idempotency_key = idempotency_key.strip()
    if not reason or len(reason) > 500 or not 1 <= len(idempotency_key) <= 128:
        raise AppException(status=422, message="A refund reason and valid idempotency key are required.",
                           message_code="MR_INVALID_REFUND")
    previous = session.scalar(select(MiniRouletteRoundResolution).where(
        MiniRouletteRoundResolution.idempotency_key == idempotency_key))
    if previous:
        if previous.round_id != round_id or previous.operator_user_id != operator_user_id or previous.reason != reason:
            raise AppException(status=409, message="This idempotency key was already used for another resolution.",
                               message_code="ERR_IDEMPOTENCY_CONFLICT")
        return session.get(MiniRouletteRound, round_id)

    row = session.scalar(select(MiniRouletteRound).where(
        MiniRouletteRound.id == round_id).with_for_update())
    if row is None:
        raise AppException(status=404, message="Roulette round not found.", message_code="MR_ROUND_NOT_FOUND")
    if row.status != "REVIEW_REQUIRED" or row.wallet_hold_id is None:
        raise AppException(status=409, message="Only a round held for RNG review can be refunded.",
                           message_code="MR_ROUND_NOT_REFUNDABLE")
    hold = session.scalar(select(WalletHold).where(WalletHold.id == row.wallet_hold_id).with_for_update())
    if hold is None or hold.status != "ACTIVE":
        raise AppException(status=409, message="The round's Main Wallet reservation is no longer active.",
                           message_code="MR_HOLD_NOT_ACTIVE")

    session.add(MiniRouletteRoundResolution(round_id=row.id, operator_user_id=operator_user_id,
        action="REFUND", reason=reason, idempotency_key=idempotency_key))
    WalletLedgerService.lock_for_user(session, row.user_id)
    WalletLedgerService.release(session, hold.id, f"mini-roulette:admin-refund:{idempotency_key}",
        entry_type=WalletEntryType.MINI_ROULETTE_RELEASE.value)
    row.status = "REFUNDED"
    row.settled_at = datetime.utcnow()
    if producer_enabled("MINI_ROULETTE_SETTLEMENT"):
        wallet = session.scalar(select(Wallet).where(Wallet.id == hold.wallet_id))
        add_outbox_event(session, aggregate_type="mini_roulette_round", aggregate_id=row.id,
            event_type="MINI_ROULETTE_REFUND", dedup_key=f"mini-roulette:{row.id}:refund",
            payload={"userId": row.user_id, "message": {"type": "MR_ROUND_REFUNDED", "data": round_view(row)}})
        if wallet:
            add_outbox_event(session, aggregate_type="mini_roulette_round", aggregate_id=row.id,
                event_type="MINI_ROULETTE_WALLET", dedup_key=f"mini-roulette:{row.id}:refund-wallet",
                payload={"userId": row.user_id, "message": {"code": "UPD_BALANCE", "data": {
                    "cash": float(wallet.cash_balance), "bonus": float(wallet.bonus_balance),
                    "balance": float(wallet.total_balance), "wagerReq": float(wallet.wager_requirement),
                    "version": wallet.balance_version}}})
    session.commit()
    session.refresh(row)
    return row
