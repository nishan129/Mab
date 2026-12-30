"""Versioned encryption keys for data that must survive application-key rotation."""
from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.config import settings

_SEED_PREFIX = b"sat-seed-enc:v2:"


def _configured_keys() -> dict[str, str]:
    return {key_id: value.get_secret_value() for key_id, value in (settings.DATA_ENCRYPTION_KEYS or {}).items()}


def active_key_id() -> str:
    return settings.DATA_ENCRYPTION_ACTIVE_KEY_ID or "legacy"


def legacy_payout_key() -> bytes:
    if settings.WITHDRAWAL_ENCRYPTION_KEY:
        return settings.WITHDRAWAL_ENCRYPTION_KEY.get_secret_value().encode("ascii")
    return base64.urlsafe_b64encode(hashlib.sha256(settings.SECRET_KEY.get_secret_value().encode()).digest())


def payout_key(key_id: str) -> bytes:
    keys = _configured_keys()
    if key_id in keys:
        key = base64.urlsafe_b64encode(hashlib.sha256(keys[key_id].encode("utf-8")).digest())
    elif key_id == "legacy":
        key = legacy_payout_key()
    else:
        raise ValueError(f"Encryption key ID {key_id!r} is not configured")
    Fernet(key)
    return key


def payout_decryption_keys() -> list[bytes]:
    candidates: list[bytes] = []
    for value in _configured_keys().values():
        material = value.encode("utf-8")
        candidates.append(base64.urlsafe_b64encode(hashlib.sha256(material).digest()))
        try:
            Fernet(material)
            candidates.append(material)
        except (ValueError, TypeError):
            pass
    candidates.extend([legacy_payout_key(), base64.urlsafe_b64encode(
        hashlib.sha256(settings.SECRET_KEY.get_secret_value().encode()).digest())])
    unique: list[bytes] = []
    for candidate in candidates:
        if candidate not in unique:
            Fernet(candidate)
            unique.append(candidate)
    return unique


def seed_key(game: str, key_id: str) -> bytes:
    if game not in {"mini-roulette", "road-crossing", "admin-totp"}:
        raise ValueError("Unknown game seed encryption domain")
    key_material = _configured_keys().get(key_id)
    if key_material is None:
        if key_id != "legacy":
            raise ValueError(f"Encryption key ID {key_id!r} is not configured")
        key_material = settings.SECRET_KEY.get_secret_value()
    return seed_key_from_material(game, key_material)


def legacy_seed_keys(game: str) -> list[bytes]:
    materials = [settings.SECRET_KEY.get_secret_value(), *_configured_keys().values()]
    result: list[bytes] = []
    for material in materials:
        key = seed_key_from_material(game, material)
        if key not in result:
            result.append(key)
    return result


def seed_key_from_material(game: str, material: str) -> bytes:
    if game == "mini-roulette":
        salt, info = b"sat-mini-roulette-keys-v1", b"aes256gcm-server-seed-encryption"
    elif game == "road-crossing":
        salt, info = b"sat-road-crossing-keys-v1", b"road-crossing-aes256gcm"
    elif game == "admin-totp":
        salt, info = b"sat-admin-totp-keys-v1", b"fernet-authenticator-seed"
    else:
        raise ValueError("Unknown game seed encryption domain")
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=info).derive(material.encode("utf-8"))


def wrap_seed_ciphertext(key_id: str, ciphertext: bytes) -> bytes:
    encoded_id = key_id.encode("ascii")
    if not encoded_id or len(encoded_id) > 64 or b":" in encoded_id:
        raise ValueError("Invalid encryption key ID")
    return _SEED_PREFIX + encoded_id + b":" + ciphertext


def unwrap_seed_ciphertext(ciphertext: bytes) -> tuple[str, bytes]:
    if not ciphertext.startswith(_SEED_PREFIX):
        return "legacy", ciphertext
    remainder = ciphertext[len(_SEED_PREFIX):]
    key_id, separator, payload = remainder.partition(b":")
    if not separator or not key_id or len(key_id) > 64:
        raise ValueError("Malformed encrypted seed envelope")
    try:
        return key_id.decode("ascii"), payload
    except UnicodeDecodeError as exc:
        raise ValueError("Malformed encrypted seed key ID") from exc
