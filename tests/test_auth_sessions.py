from datetime import datetime, timedelta
import pytest
from concurrent.futures import ThreadPoolExecutor
import threading
import uuid
import hashlib

from jose import jwt
from sqlalchemy import select, update
from sqlalchemy.orm import sessionmaker
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.core.exceptions import UnauthorizedException
from app.core.security import create_access_token, decode_token, get_password_hash, revoke_token
from app.database import Base
from app.models.auth_state import RefreshToken, StepUpToken
from app.models.user import User, UserCredential
from app.services.auth_service import AuthService
@pytest.fixture
def auth_db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    with sessions() as session:
        user = User(mobile=f"919{uuid.uuid4().int % 10**9:09d}", status="ACTIVE")
        session.add(user)
        session.flush()
        session.add(UserCredential(user_id=user.id, identity_type="PHONE_PASSWORD",
                                   identifier=user.mobile, credential_hash=get_password_hash("test-password-123")))
        session.commit()
        yield session, user
    Base.metadata.drop_all(engine)
    engine.dispose()


def test_access_token_uses_configured_short_lifetime():
    token = create_access_token(123)
    claims = jwt.get_unverified_claims(token)
    assert 899 <= claims["exp"] - claims["iat"] <= 901
    assert settings.ACCESS_TOKEN_EXPIRE_MINUTES == 15


def test_refresh_rotation_and_reuse_revokes_family(auth_db):
    session, user = auth_db
    family_id = str(uuid.uuid4())
    raw = AuthService.issue_refresh_token(session, user.id, family_id, "127.0.0.1", "test")
    rotated = AuthService.rotate_refresh_token(session, raw, "127.0.0.1", "test")
    assert rotated["refresh_token"] != raw
    with pytest.raises(UnauthorizedException):
        AuthService.rotate_refresh_token(session, raw, "127.0.0.1", "test")
    assert session.execute(select(RefreshToken).where(RefreshToken.family_id == family_id,
        RefreshToken.revoked_at.is_not(None))).scalars().all()
    with pytest.raises(UnauthorizedException):
        AuthService.rotate_refresh_token(session, rotated["refresh_token"], "127.0.0.1", "test")


def test_logout_revokes_refresh_family_and_access_token(auth_db):
    session, user = auth_db
    family_id = str(uuid.uuid4())
    AuthService.issue_refresh_token(session, user.id, family_id, None, None)
    access = create_access_token(user.id, family_id=family_id)
    AuthService.logout(access, session)
    assert decode_token(access, session) is None
    assert session.execute(select(RefreshToken).where(RefreshToken.family_id == family_id,
        RefreshToken.revoked_at.is_not(None))).scalars().all()


def test_withdrawal_step_up_is_password_checked_single_use_and_expires(auth_db):
    session, user = auth_db
    with pytest.raises(Exception):
        AuthService.create_step_up_token(session, user.id, "incorrect-password", "127.0.0.1")
    token = AuthService.create_step_up_token(session, user.id, "test-password-123", "127.0.0.1")
    AuthService.consume_step_up_token(session, user.id, token, ip="127.0.0.1")
    with pytest.raises(Exception):
        AuthService.consume_step_up_token(session, user.id, token, ip="127.0.0.1")

    expired = AuthService.create_step_up_token(session, user.id, "test-password-123", "127.0.0.1")
    session.execute(update(StepUpToken).where(
        StepUpToken.token_hash == hashlib.sha256(expired.encode()).hexdigest()
    ).values(expires_at=datetime.utcnow() - timedelta(seconds=1)))
    session.commit()
    with pytest.raises(Exception):
        AuthService.consume_step_up_token(session, user.id, expired, ip="127.0.0.1")


def test_concurrent_refresh_only_rotates_once_and_revokes_family(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'refresh-race.db'}",
                           connect_args={"check_same_thread": False, "timeout": 15})
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    raw = "race-refresh-token-" + uuid.uuid4().hex
    token_hash = hashlib.sha256(raw.encode()).hexdigest()
    with sessions() as session:
        user = User(mobile=f"919{uuid.uuid4().int % 10**9:09d}", status="ACTIVE")
        session.add(user)
        session.flush()
        session.add(RefreshToken(token_hash=token_hash, user_id=user.id, family_id=str(uuid.uuid4()),
                                 expires_at=datetime.utcnow() + timedelta(days=30)))
        session.commit()

    barrier = threading.Barrier(2)

    def rotate():
        with sessions() as session:
            barrier.wait()
            try:
                return AuthService.rotate_refresh_token(session, raw, "127.0.0.1", "test")
            except UnauthorizedException:
                return None

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: rotate(), range(2)))
        assert sum(result is not None for result in results) == 1
        with sessions() as session:
            rows = session.execute(select(RefreshToken)).scalars().all()
            assert all(row.revoked_at is not None for row in rows)
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()
