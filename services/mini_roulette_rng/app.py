from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import re
import uuid
from datetime import datetime, timezone

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import BigInteger, CheckConstraint, DateTime, JSON, String, UniqueConstraint, create_engine, inspect, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker


class Base(DeclarativeBase):
    pass


class Commitment(Base):
    __tablename__ = "mini_roulette_rng_commitments"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    round_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    server_seed_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    encrypted_seed: Mapped[bytes] = mapped_column(nullable=False)
    seed_iv: Mapped[bytes] = mapped_column(nullable=False)
    nonce: Mapped[int] = mapped_column(BigInteger, nullable=False, unique=True)
    protocol_version: Mapped[str] = mapped_column(String(24), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    receipt: Mapped[dict] = mapped_column(JSON, nullable=False)
    draw: Mapped[dict | None] = mapped_column(JSON)
    __table_args__ = (CheckConstraint("nonce >= 0", name="ck_mr_rng_nonce"),)


service_token = os.getenv("MINI_ROULETTE_RNG_SERVICE_TOKEN", "")


def _bytes_setting(name: str, size: int) -> bytes:
    value = os.getenv(name, "")
    if not value:
        if os.getenv("ENVIRONMENT", "development").lower() == "production" or service_token:
            raise RuntimeError(f"{name} is required in production")
        return secrets.token_bytes(size)
    try:
        decoded = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except Exception as exc:
        raise RuntimeError(f"{name} must be a URL-safe base64 encoded key") from exc
    if len(decoded) != size:
        raise RuntimeError(f"{name} must encode exactly {size} bytes")
    return decoded


def _canonical(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def _draw(seed: bytes, round_id: str, client_seed: str, nonce: int, protocol: str) -> tuple[int, str]:
    """HMAC-SHA256 counter stream with unbiased rejection sampling into [1, 12]."""
    message = f"sat-mini-roulette-v1:{protocol}:{round_id}:{client_seed}:{nonce}:".encode("utf-8")
    space, outcomes = 1 << 32, 12
    ceiling = space - space % outcomes
    counter = 0
    while True:
        block = hmac.new(seed, message + counter.to_bytes(8, "big"), hashlib.sha256).digest()
        word = int.from_bytes(block[:4], "big")
        if word < ceiling:
            return word % outcomes + 1, block.hex()
        counter += 1


private_key = Ed25519PrivateKey.from_private_bytes(_bytes_setting("MINI_ROULETTE_RNG_SIGNING_KEY", 32))
encryption_key = _bytes_setting("MINI_ROULETTE_RNG_ENCRYPTION_KEY", 32)
database_url = os.getenv("MINI_ROULETTE_RNG_DATABASE_URL", "sqlite:////tmp/mini_roulette_rng.sqlite3")
if os.getenv("ENVIRONMENT", "development").lower() == "production":
    if not service_token or len(service_token) < 32:
        raise RuntimeError("MINI_ROULETTE_RNG_SERVICE_TOKEN must be at least 32 characters in production")
    if not database_url.startswith(("postgresql://", "postgresql+psycopg://")):
        raise RuntimeError("MINI_ROULETTE_RNG_DATABASE_URL must use a separate PostgreSQL database in production")
if database_url.startswith("postgresql://"):
    database_url = re.sub(r"^postgresql://", "postgresql+psycopg://", database_url)

connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
engine = create_engine(database_url, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(engine, expire_on_commit=False)
public_key = base64.urlsafe_b64encode(private_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode().rstrip("=")
app = FastAPI(title="Private Mini Roulette RNG", docs_url=None, redoc_url=None)
bearer = HTTPBearer(auto_error=False)


def require_service(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    supplied = credentials.credentials if credentials else ""
    if not service_token or not hmac.compare_digest(supplied, service_token):
        raise HTTPException(status_code=401, detail="Invalid service credentials")


def _sign(body: dict) -> dict:
    return {**body, "key_id": hashlib.sha256(public_key.encode()).hexdigest()[:16],
            "signature": base64.urlsafe_b64encode(private_key.sign(_canonical(body))).decode().rstrip("=")}


@app.on_event("startup")
def initialize_store():
    if os.getenv("ENVIRONMENT", "development").lower() != "production":
        Base.metadata.create_all(engine)


class NewCommitment(BaseModel):
    round_id: str = Field(min_length=36, max_length=36)
    protocol_version: str = Field(default="v1", pattern="^v1$")


class NewDraw(BaseModel):
    commitment_id: str = Field(min_length=36, max_length=36)
    round_id: str = Field(min_length=36, max_length=36)
    client_seed: str = Field(min_length=16, max_length=128, pattern="^[A-Za-z0-9_-]+$")
    config_hash: str = Field(pattern="^[0-9a-f]{64}$")


@app.get("/health")
def health():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            if not inspect(connection).has_table("mini_roulette_rng_commitments"):
                raise RuntimeError("RNG schema has not been migrated")
    except Exception as exc:
        raise HTTPException(status_code=503, detail="RNG store unavailable") from exc
    return {"status": "ok", "service": "mini-roulette-rng"}


@app.get("/internal/v1/rng/keys", dependencies=[Depends(require_service)])
def keys():
    return {"algorithm": "Ed25519", "public_key": public_key,
            "key_id": hashlib.sha256(public_key.encode()).hexdigest()[:16]}


@app.post("/internal/v1/rng/commitments", dependencies=[Depends(require_service)])
def create_commitment(request: NewCommitment):
    try:
        uuid.UUID(request.round_id)
    except ValueError as exc:
        raise HTTPException(422, "Round identifier must be a UUID") from exc
    with SessionLocal() as session:
        current = session.scalar(select(Commitment).where(Commitment.round_id == request.round_id))
        if current:
            return current.receipt
        seed = secrets.token_bytes(32)
        now = datetime.now(timezone.utc)
        row_id, nonce = str(uuid.uuid4()), secrets.randbits(63)
        body = {"commitment_id": row_id, "round_id": request.round_id,
                "server_seed_hash": hashlib.sha256(seed).hexdigest(), "nonce": nonce,
                "protocol_version": request.protocol_version, "created_at": now.isoformat(),
                "algorithm": "HMAC-SHA256/REJECTION-SAMPLING-v1"}
        receipt = _sign(body)
        seed_iv = secrets.token_bytes(12)
        encrypted = AESGCM(encryption_key).encrypt(seed_iv, seed, row_id.encode())
        session.add(Commitment(id=row_id, round_id=request.round_id, server_seed_hash=body["server_seed_hash"],
            encrypted_seed=encrypted, seed_iv=seed_iv, nonce=nonce, protocol_version=request.protocol_version,
            created_at=now, receipt=receipt))
        try:
            session.commit()
        except Exception:
            session.rollback()
            # Concurrent retries return the winner's immutable commitment.
            current = session.scalar(select(Commitment).where(Commitment.round_id == request.round_id))
            if current:
                return current.receipt
            raise
        return receipt


@app.post("/internal/v1/rng/draws", dependencies=[Depends(require_service)])
def finalize_draw(request: NewDraw):
    with SessionLocal() as session:
        row = session.scalar(select(Commitment).where(
            Commitment.id == request.commitment_id, Commitment.round_id == request.round_id).with_for_update())
        if row is None:
            raise HTTPException(404, "Commitment not found")
        if row.draw:
            if row.draw["client_seed"] != request.client_seed or row.draw["config_hash"] != request.config_hash:
                raise HTTPException(409, "Draw was already finalized with different input")
            return row.draw
        seed = AESGCM(encryption_key).decrypt(row.seed_iv, row.encrypted_seed, row.id.encode())
        number, digest = _draw(seed, row.round_id, request.client_seed, row.nonce, row.protocol_version)
        body = {"receipt_id": str(uuid.uuid4()), "commitment_id": row.id, "round_id": row.round_id,
                "server_seed_hash": row.server_seed_hash, "server_seed": seed.hex(),
                "client_seed": request.client_seed, "nonce": row.nonce, "number": number,
                "draw_digest": digest, "config_hash": request.config_hash,
                "protocol_version": row.protocol_version,
                "finalized_at": datetime.now(timezone.utc).isoformat()}
        row.draw = _sign(body)
        session.commit()
        return row.draw
