"""Server-side Mini Roulette RNG and provably fair receipt helpers.

This module runs inside the existing API and uses the application's PostgreSQL
round row for seed persistence. A server seed is encrypted before it is stored;
the seed is revealed only in its signed draw receipt after the spin is accepted.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import uuid
from datetime import datetime, timezone
from functools import lru_cache

from cryptography.exceptions import InvalidTag, InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.config import settings
from app.services import data_encryption

_PROTOCOL = "v1"
_SEED_AAD = b"sat-mini-roulette-server-seed:v1:"


@lru_cache(maxsize=8)
def _keys(secret_key: str) -> tuple[bytes, bytes]:
    """Derive independent signing and seed-encryption keys from the existing app secret."""
    signing_seed = HKDF(
        algorithm=hashes.SHA256(), length=32, salt=b"sat-mini-roulette-keys-v1",
        info=b"ed25519-signing-seed",
    ).derive(secret_key.encode("utf-8"))
    encryption_key = HKDF(
        algorithm=hashes.SHA256(), length=32, salt=b"sat-mini-roulette-keys-v1",
        info=b"aes256gcm-server-seed-encryption",
    ).derive(secret_key.encode("utf-8"))
    return signing_seed, encryption_key


def _signing_private_key() -> Ed25519PrivateKey:
    seed, _ = _keys(settings.SECRET_KEY.get_secret_value())
    return Ed25519PrivateKey.from_private_bytes(seed)


def _encryption_key() -> bytes:
    _, key = _keys(settings.SECRET_KEY.get_secret_value())
    return key


def _canonical(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def _public_key_bytes() -> bytes:
    return _signing_private_key().public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)


def proof_key_info() -> dict[str, str]:
    public_key = base64.urlsafe_b64encode(_public_key_bytes()).decode("ascii").rstrip("=")
    return {
        "algorithm": "Ed25519",
        "public_key": public_key,
        "key_id": hashlib.sha256(public_key.encode("ascii")).hexdigest()[:16],
    }


def _sign(body: dict) -> dict:
    key_info = proof_key_info()
    signed_body = {**body, "proof_public_key": key_info["public_key"]}
    signature = _signing_private_key().sign(_canonical(signed_body))
    return {
        **signed_body,
        "key_id": key_info["key_id"],
        "signature": base64.urlsafe_b64encode(signature).decode("ascii").rstrip("="),
    }


def verify_signed(receipt: dict) -> dict:
    if not isinstance(receipt, dict):
        raise ValueError("Malformed Mini Roulette RNG receipt")
    signature = receipt.get("signature")
    if not isinstance(signature, str):
        raise ValueError("Mini Roulette RNG receipt has no signature")
    body = {key: value for key, value in receipt.items() if key not in {"signature", "key_id"}}
    key_info = proof_key_info()
    if (receipt.get("key_id") != key_info["key_id"]
            or body.get("proof_public_key") != key_info["public_key"]):
        raise ValueError("Unrecognized Mini Roulette proof key")
    try:
        signature_bytes = base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
        Ed25519PublicKey.from_public_bytes(_public_key_bytes()).verify(signature_bytes, _canonical(body))
    except (ValueError, TypeError, InvalidSignature) as exc:
        raise ValueError("Mini Roulette RNG receipt signature is invalid") from exc
    return body


def _draw(seed: bytes, round_id: str, client_seed: str, nonce: int) -> tuple[int, str]:
    """HMAC-SHA256 counter stream with rejection sampling into [1, 12]."""
    message = f"sat-mini-roulette-v1:{_PROTOCOL}:{round_id}:{client_seed}:{nonce}:".encode("utf-8")
    space, outcomes = 1 << 32, 12
    ceiling = space - space % outcomes
    counter = 0
    while True:
        block = hmac.new(seed, message + counter.to_bytes(8, "big"), hashlib.sha256).digest()
        word = int.from_bytes(block[:4], "big")
        if word < ceiling:
            return word % outcomes + 1, block.hex()
        counter += 1


def create_commitment(round_id: str) -> tuple[dict, bytes, bytes]:
    """Create a signed server-seed commitment and its encrypted database payload."""
    seed = secrets.token_bytes(32)
    commitment_id = str(uuid.uuid4())
    nonce = secrets.randbits(63)
    created_at = datetime.now(timezone.utc).isoformat()
    body = {
        "commitment_id": commitment_id,
        "round_id": round_id,
        "server_seed_hash": hashlib.sha256(seed).hexdigest(),
        "nonce": nonce,
        "protocol_version": _PROTOCOL,
        "created_at": created_at,
        "algorithm": "HMAC-SHA256/REJECTION-SAMPLING-v1",
    }
    receipt = _sign(body)
    seed_iv = secrets.token_bytes(12)
    if settings.DATA_ENCRYPTION_KEYS:
        key_id = data_encryption.active_key_id()
        encrypted = AESGCM(data_encryption.seed_key("mini-roulette", key_id)).encrypt(
            seed_iv, seed, _SEED_AAD + commitment_id.encode("ascii"))
        encrypted_seed = data_encryption.wrap_seed_ciphertext(key_id, encrypted)
    else:
        encrypted_seed = AESGCM(_encryption_key()).encrypt(seed_iv, seed, _SEED_AAD + commitment_id.encode("ascii"))
    return receipt, encrypted_seed, seed_iv


def create_draw_receipt(round_record) -> dict:
    """Reveal and sign the deterministic result for an accepted database round."""
    if not round_record.encrypted_server_seed or not round_record.server_seed_iv:
        raise ValueError("Round has no locally persisted encrypted server seed")
    try:
        key_id, ciphertext = data_encryption.unwrap_seed_ciphertext(round_record.encrypted_server_seed)
        aad = _SEED_AAD + round_record.commitment_id.encode("ascii")
        if key_id != "legacy":
            seed = AESGCM(data_encryption.seed_key("mini-roulette", key_id)).decrypt(
                round_record.server_seed_iv, ciphertext, aad)
        else:
            seed = None
            for key in data_encryption.legacy_seed_keys("mini-roulette"):
                try:
                    seed = AESGCM(key).decrypt(round_record.server_seed_iv, ciphertext, aad)
                    break
                except InvalidTag:
                    continue
            if seed is None:
                raise InvalidTag
    except InvalidTag as exc:
        raise ValueError("Stored server seed failed authenticated decryption") from exc
    if len(seed) != 32 or not hmac.compare_digest(hashlib.sha256(seed).hexdigest(), round_record.commitment_hash):
        raise ValueError("Stored server seed does not match its commitment")
    number, digest = _draw(seed, round_record.id, round_record.client_seed, round_record.nonce)
    body = {
        "receipt_id": str(uuid.uuid4()),
        "commitment_id": round_record.commitment_id,
        "round_id": round_record.id,
        "server_seed_hash": round_record.commitment_hash,
        "server_seed": seed.hex(),
        "client_seed": round_record.client_seed,
        "nonce": round_record.nonce,
        "number": number,
        "draw_digest": digest,
        "config_hash": round_record.config_hash,
        "protocol_version": _PROTOCOL,
        "finalized_at": datetime.now(timezone.utc).isoformat(),
        "algorithm": "HMAC-SHA256/REJECTION-SAMPLING-v1",
    }
    return _sign(body)

