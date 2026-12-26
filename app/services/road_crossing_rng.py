"""Domain-separated commitments and deterministic, unbiased per-lane results."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import uuid
from datetime import datetime, timezone

from cryptography.exceptions import InvalidTag, InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from app.config import settings
from app.services import data_encryption

PROTOCOL = "road-crossing-hmac-rejection-v1"
AAD = b"sat-road-crossing-seed:v1:"
DOMAIN_SALT = b"sat-road-crossing-keys-v1"


def _keys() -> tuple[bytes, bytes]:
    secret = settings.SECRET_KEY.get_secret_value().encode("utf-8")
    signing = HKDF(algorithm=hashes.SHA256(), length=32, salt=DOMAIN_SALT,
        info=b"road-crossing-ed25519").derive(secret)
    encryption = HKDF(algorithm=hashes.SHA256(), length=32, salt=DOMAIN_SALT,
        info=b"road-crossing-aes256gcm").derive(secret)
    return signing, encryption


def _private_key() -> Ed25519PrivateKey:
    return Ed25519PrivateKey.from_private_bytes(_keys()[0])


def _canonical(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def _sign(body: dict) -> dict:
    public = base64.urlsafe_b64encode(_private_key().public_key().public_bytes(
        Encoding.Raw, PublicFormat.Raw)).decode("ascii").rstrip("=")
    key_id = hashlib.sha256(public.encode("ascii")).hexdigest()[:16]
    payload = {**body, "proof_public_key": public, "key_id": key_id}
    payload["signature"] = base64.urlsafe_b64encode(_private_key().sign(_canonical(payload))).decode("ascii").rstrip("=")
    return payload


def verify_receipt(receipt: dict) -> dict:
    if not isinstance(receipt, dict) or not isinstance(receipt.get("signature"), str):
        raise ValueError("Malformed Road Crossing receipt")
    body = {key: val for key, val in receipt.items() if key != "signature"}
    public = base64.urlsafe_b64encode(_private_key().public_key().public_bytes(
        Encoding.Raw, PublicFormat.Raw)).decode("ascii").rstrip("=")
    if body.get("proof_public_key") != public or body.get("key_id") != hashlib.sha256(public.encode("ascii")).hexdigest()[:16]:
        raise ValueError("Unknown Road Crossing signing key")
    try:
        raw = base64.urlsafe_b64decode(receipt["signature"] + "=" * (-len(receipt["signature"]) % 4))
        Ed25519PublicKey.from_public_bytes(_private_key().public_key().public_bytes(
            Encoding.Raw, PublicFormat.Raw)).verify(raw, _canonical(body))
    except (ValueError, TypeError, InvalidSignature) as exc:
        raise ValueError("Invalid Road Crossing receipt signature") from exc
    return body


def public_key_info() -> dict[str, str]:
    public = base64.urlsafe_b64encode(_private_key().public_key().public_bytes(
        Encoding.Raw, PublicFormat.Raw)).decode("ascii").rstrip("=")
    return {"algorithm": "Ed25519", "key_id": hashlib.sha256(public.encode("ascii")).hexdigest()[:16],
        "public_key": public}


def create_commitment(round_id: str, rules_hash: str, nonce: str) -> tuple[str, dict, bytes, bytes]:
    seed = secrets.token_bytes(32)
    seed_hash = hashlib.sha256(seed).hexdigest()
    commitment = hashlib.sha256(f"{PROTOCOL}:{round_id}:{nonce}:{rules_hash}:{seed_hash}".encode("ascii")).hexdigest()
    receipt = _sign({"round_id": round_id, "nonce": nonce, "rules_hash": rules_hash,
        "protocol": PROTOCOL, "server_seed_hash": seed_hash, "commitment": commitment,
        "created_at": datetime.now(timezone.utc).isoformat()})
    iv = secrets.token_bytes(12)
    if settings.DATA_ENCRYPTION_KEYS:
        key_id = data_encryption.active_key_id()
        payload = AESGCM(data_encryption.seed_key("road-crossing", key_id)).encrypt(
            iv, seed, AAD + round_id.encode("ascii"))
        encrypted = data_encryption.wrap_seed_ciphertext(key_id, payload)
    else:
        encrypted = AESGCM(_keys()[1]).encrypt(iv, seed, AAD + round_id.encode("ascii"))
    return commitment, receipt, encrypted, iv


def decrypt_seed(round_record) -> bytes:
    if not round_record.encrypted_server_seed or not round_record.server_seed_iv:
        raise ValueError("Round seed is unavailable")
    key_id, ciphertext = data_encryption.unwrap_seed_ciphertext(round_record.encrypted_server_seed)
    aad = AAD + round_record.id.encode("ascii")
    if key_id != "legacy":
        seed = AESGCM(data_encryption.seed_key("road-crossing", key_id)).decrypt(
            round_record.server_seed_iv, ciphertext, aad)
    else:
        seed = None
        for key in data_encryption.legacy_seed_keys("road-crossing"):
            try:
                seed = AESGCM(key).decrypt(round_record.server_seed_iv, ciphertext, aad)
                break
            except InvalidTag:
                continue
        if seed is None:
            raise InvalidTag
    if len(seed) != 32 or not hmac.compare_digest(hashlib.sha256(seed).hexdigest(),
            round_record.commitment_receipt.get("server_seed_hash", "")):
        raise ValueError("Round seed does not match commitment")
    return seed


def lane_result(seed: bytes, round_id: str, nonce: str, client_seed: str, rules_hash: str,
                lane: int, previous_threshold: int, threshold: int, scale: int) -> tuple[bool, str]:
    message = f"{PROTOCOL}:{round_id}:{nonce}:{rules_hash}:{client_seed}:{lane}:".encode("ascii")
    space = 1 << 32
    ceiling = space - space % previous_threshold
    counter = 0
    while True:
        block = hmac.new(seed, message + counter.to_bytes(8, "big"), hashlib.sha256).digest()
        word = int.from_bytes(block[:4], "big")
        if word < ceiling:
            sample = word % previous_threshold
            return sample < threshold, block.hex()
        counter += 1


def create_result_receipt(round_record, action_rows: list, outcome: str, gross_paid_minor: int,
                          refund_minor: int, net_result_minor: int) -> dict:
    seed = decrypt_seed(round_record)
    body = {"protocol": PROTOCOL, "round_id": round_record.id, "ruleset_id": round_record.ruleset_id,
        "rules_hash": round_record.commitment_receipt["rules_hash"], "rules": round_record.ruleset.terms,
        "nonce": round_record.nonce,
        "commitment": round_record.commitment_hash, "server_seed_hash": hashlib.sha256(seed).hexdigest(),
        "server_seed": seed.hex(), "client_seed": round_record.client_seed,
        "actions": [{"version": row.version, "action": row.action, "outcome": row.outcome,
            "lane": row.lane, "draw_digest": row.draw_digest} for row in action_rows],
        "outcome": outcome, "stake_minor": round_record.stake_minor,
        "gross_paid_minor": gross_paid_minor, "refund_minor": refund_minor,
        "net_result_minor": net_result_minor, "finalized_at": datetime.now(timezone.utc).isoformat()}
    return _sign(body)


def create_free_result_receipt(round_record, action_rows: list, outcome: str) -> dict:
    seed = decrypt_seed(round_record)
    return _sign({"protocol": PROTOCOL, "mode": "FREE_PLAY", "round_id": round_record.id,
        "ruleset_id": round_record.ruleset_id, "rules_hash": round_record.ruleset.rules_hash,
        "rules": round_record.ruleset.terms, "nonce": round_record.nonce,
        "commitment": round_record.commitment_hash, "server_seed_hash": hashlib.sha256(seed).hexdigest(),
        "server_seed": seed.hex(), "client_seed": round_record.client_seed,
        "actions": [{"version": row.version, "action": "STOP" if row.action == "RETURN" else row.action,
            "outcome": row.outcome, "lane": row.lane, "draw_digest": row.draw_digest} for row in action_rows],
        "outcome": outcome, "score": round_record.last_safe_lane,
        "finalized_at": datetime.now(timezone.utc).isoformat()})
