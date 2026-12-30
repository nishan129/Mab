import logging
import time
import hashlib
import re
import secrets
import uuid
from datetime import datetime, timedelta
from typing import Optional, Dict, Any
from sqlalchemy.orm import Session, selectinload
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app.models.user import User, UserCredential
from app.models.auth_state import RefreshToken, StepUpToken
from app.models.wallet import Wallet
from app.models.vip import VipLevel, UserVipProgress
from app.schemas.auth import (
    PhoneLoginRequest,
    PhoneRegisterRequest,
    AuthResponseData,
    WalletSnapshot,
    VipInfo
)
from app.core.security import (verify_password, get_password_hash, create_access_token,
    create_refresh_token, decode_refresh_token, revoke_token, decode_token)
from app.core.exceptions import (
    AppException,
    BadRequestException,
    AccountHoldException,
    UnauthorizedException,
)
from app.core.compliance_guard import compliance_guard
from app.config import settings
from app.services.firebase_phone import VerifiedSignupPhone

logger = logging.getLogger(__name__)

class AuthService:
    @staticmethod
    def session_deadline(started_at: datetime) -> datetime:
        return started_at + timedelta(days=settings.AUTH_ABSOLUTE_SESSION_DAYS)

    @staticmethod
    def _token_hash(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    @classmethod
    def issue_refresh_token(cls, session: Session, user_id: int, family_id: str,
                            ip: Optional[str], user_agent: Optional[str], *, started_at: datetime | None = None) -> str:
        now = started_at or datetime.utcnow()
        expires_at = min(now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS), cls.session_deadline(now))
        token = create_refresh_token(user_id, issued_at=now, expires_at=expires_at)
        session.add(RefreshToken(
            token_hash=cls._token_hash(token), user_id=user_id, family_id=family_id,
            expires_at=expires_at, session_started_at=now,
            ip=ip, user_agent=(user_agent or "")[:512] or None,
        ))
        session.commit()
        return token

    @classmethod
    def rotate_refresh_token(cls, session: Session, raw_token: str, ip: Optional[str],
                             user_agent: Optional[str]) -> Dict[str, Any]:
        claims = decode_refresh_token(raw_token)
        if claims is None:
            raise UnauthorizedException("Refresh token is invalid or expired")
        token_hash = cls._token_hash(raw_token)
        row = session.execute(select(RefreshToken).where(
            RefreshToken.token_hash == token_hash
        ).with_for_update()).scalars().first()
        if row is None or str(row.user_id) != claims["sub"]:
            raise UnauthorizedException("Refresh token is invalid")
        now = datetime.utcnow()
        if row.used_at is not None or row.revoked_at is not None:
            family_id = row.family_id
            session.rollback()
            cls.revoke_refresh_family(session, family_id)
            session.commit()
            raise UnauthorizedException("Refresh token reuse detected; please sign in again")
        started_at = session.scalar(select(func.min(RefreshToken.session_started_at)).where(
            RefreshToken.family_id == row.family_id, RefreshToken.user_id == row.user_id,
        ))
        deadline = cls.session_deadline(started_at)
        if min(row.expires_at, deadline) <= now:
            raise UnauthorizedException("Refresh token has expired")

        expires_at = min(now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS), deadline)
        replacement = create_refresh_token(row.user_id, issued_at=now, expires_at=expires_at)
        replacement_hash = cls._token_hash(replacement)
        changed = session.execute(update(RefreshToken).where(
            RefreshToken.token_hash == token_hash,
            RefreshToken.used_at.is_(None),
            RefreshToken.revoked_at.is_(None),
            RefreshToken.expires_at > now,
        ).values(used_at=now, replaced_by=replacement_hash))
        if changed.rowcount != 1:
            session.rollback()
            row = session.execute(select(RefreshToken).where(
                RefreshToken.token_hash == token_hash
            ).with_for_update()).scalars().first()
            if row is not None and (row.used_at is not None or row.revoked_at is not None):
                cls.revoke_refresh_family(session, row.family_id)
                session.commit()
            raise UnauthorizedException("Refresh token reuse detected; please sign in again")

        user = session.get(User, row.user_id)
        if user is None or user.status in {"BANNED", "RESTRICTED"}:
            cls.revoke_refresh_family(session, row.family_id)
            session.commit()
            raise UnauthorizedException("Account cannot refresh this session")
        session.add(RefreshToken(
            token_hash=replacement_hash, user_id=row.user_id, family_id=row.family_id,
            expires_at=expires_at, session_started_at=started_at,
            ip=ip, user_agent=(user_agent or "")[:512] or None,
        ))
        session.commit()
        access = create_access_token(user.id, role=user.role, mobile=user.mobile, family_id=row.family_id,
                                     not_after=deadline)
        return {"refresh_token": replacement, "access_token": access}

    @staticmethod
    def revoke_refresh_family(session: Session, family_id: Optional[str], commit: bool = False) -> None:
        if not family_id:
            return
        session.execute(update(RefreshToken).where(
            RefreshToken.family_id == family_id,
            RefreshToken.revoked_at.is_(None),
        ).values(revoked_at=datetime.utcnow()))
        if commit:
            session.commit()

    @classmethod
    def create_step_up_token(cls, session: Session, user_id: int, password: str,
                             ip: Optional[str]) -> str:
        cred = session.execute(select(UserCredential).where(
            UserCredential.user_id == user_id,
            UserCredential.identity_type == "PHONE_PASSWORD",
        )).scalars().first()
        if not cred or not verify_password(password, cred.credential_hash or ""):
            logger.warning("auth.step_up result=failure user_id=%s action=withdrawal ip=%s", user_id, ip or "-")
            if cred:
                session.rollback()
            raise AppException(status=403, message="Password verification failed", message_code="ERR_STEP_UP_FAILED")
        token = secrets.token_urlsafe(32)
        session.add(StepUpToken(
            token_hash=cls._token_hash(token), user_id=user_id, action="withdrawal",
            expires_at=datetime.utcnow() + timedelta(minutes=settings.STEP_UP_TOKEN_EXPIRE_MINUTES),
        ))
        session.commit()
        logger.info("auth.step_up result=success user_id=%s action=withdrawal ip=%s", user_id, ip or "-")
        return token

    @classmethod
    def consume_step_up_token(cls, session: Session, user_id: int, token: str,
                              action: str = "withdrawal", ip: Optional[str] = None) -> None:
        now = datetime.utcnow()
        changed = session.execute(update(StepUpToken).where(
            StepUpToken.token_hash == cls._token_hash(token),
            StepUpToken.user_id == user_id,
            StepUpToken.action == action,
            StepUpToken.used_at.is_(None),
            StepUpToken.expires_at > now,
        ).values(used_at=now))
        if changed.rowcount != 1:
            session.rollback()
            logger.warning("auth.step_up_consume result=failure user_id=%s action=%s ip=%s", user_id, action, ip or "-")
            raise AppException(status=403, message="Step-up verification is missing, expired, or already used", message_code="ERR_STEP_UP_REQUIRED")
        session.commit()
        logger.info("auth.step_up_consume result=success user_id=%s action=%s ip=%s", user_id, action, ip or "-")

    @staticmethod
    def _normalize_phone(value: str) -> str:
        digits = re.sub(r"\D", "", value or "")
        if len(digits) == 10 and not (value or "").strip().startswith("+"):
            digits = f"{settings.DEFAULT_COUNTRY_CODE}{digits}"
        if not digits.isascii() or not (10 <= len(digits) <= 15):
            raise BadRequestException("Enter a valid mobile number")
        return digits

    @staticmethod
    def _get_or_create_vip(session: Session, user_id: int) -> UserVipProgress:
        stmt = select(UserVipProgress).where(UserVipProgress.user_id == user_id)
        progress = session.execute(stmt).scalars().first()
        if not progress:
            lvl_stmt = select(VipLevel).where(VipLevel.level == 1)
            if not session.execute(lvl_stmt).scalars().first():
                lvl1 = VipLevel(
                    level=1,
                    required_experience=0,
                    level_up_bonus=10.0,
                    daily_cashback_percent=0.5,
                    monthly_cashback_percent=1.0,
                    weekly_salary=0.0
                )
                session.add(lvl1)
                session.flush()
            progress = UserVipProgress(
                user_id=user_id,
                current_level=1,
                current_experience=0,
                daily_cashback_claimed=0.0,
                monthly_cashback_claimed=0.0
            )
            session.add(progress)
            session.flush()
        return progress

    @staticmethod
    def _build_auth_response(user: User, wallet: Wallet, vip: UserVipProgress, token: str, is_reg: bool = False) -> AuthResponseData:
        vip_info = VipInfo(
            vipLevel=vip.current_level if vip else 1,
            experience=int(vip.current_experience) if vip else 0,
            dailyCashBack=0.5,
            monthlyCashBack=1.0
        )
        wallet_snapshot = WalletSnapshot(
            balance=float(wallet.cash_balance + wallet.bonus_balance) if wallet else 0.00,
            cash=float(wallet.cash_balance) if wallet else 0.00,
            bonus=float(wallet.bonus_balance) if wallet else 0.00,
            deposit=float(wallet.deposit_balance) if wallet else 0.00,
            vip=vip_info
        )
        return AuthResponseData(
            acn="TOKEN_NAME",
            acv=token,
            userId=user.id,
            user_id=str(user.user_id),
            role=user.role,
            aid=str(user.agent_id) if user.agent_id else None,
            paid=str(user.parent_agent_id) if user.parent_agent_id else None,
            createTime=int(user.created_at.timestamp() * 1000) if user.created_at else int(time.time() * 1000),
            mobile=user.mobile,
            email=user.email,
            nickName=user.nickname or f"Player_{user.id}",
            head=user.avatar_id or "1",
            isReg=is_reg,
            frType=1,
            info=wallet_snapshot
        )

    @classmethod
    def register_phone(cls, session: Session, req: PhoneRegisterRequest, verification: VerifiedSignupPhone,
                       client_ip: str = "127.0.0.1") -> Dict[str, Any]:
        phone = verification.phone
        if req.phone != f"+{phone}":
            raise BadRequestException("Verify the same mobile number you entered.", message_code="ERR_SIGNUP_PHONE_MISMATCH")
        compliance_guard.verify_age(datetime.utcnow().year - req.age)

        aliases = {phone, f"+{phone}"}
        prefix = settings.DEFAULT_COUNTRY_CODE
        if phone.startswith(prefix) and len(phone) == len(prefix) + 10:
            aliases.add(phone[len(prefix):])
        if session.scalar(select(User.id).where(User.mobile.in_(aliases)).limit(1)) is not None:
            raise AppException(status=409, message="An account with this mobile number already exists. Please sign in.", message_code="ERR_ACCOUNT_EXISTS")
        if session.scalar(select(User.id).where(User.signup_user_id == req.signupUserId)) is not None:
            raise AppException(status=409, message="That user ID is already taken.", message_code="ERR_SIGNUP_USER_ID_EXISTS")

        inviter_id = None
        if req.referrer:
            try:
                public_id = uuid.UUID(req.referrer)
            except (ValueError, TypeError):
                try:
                    inviter_id = session.execute(select(User.id).where(User.id == int(req.referrer))).scalar_one_or_none()
                except (ValueError, TypeError):
                    inviter_id = None
            else:
                inviter_id = session.execute(select(User.id).where(User.user_id == public_id)).scalar_one_or_none()

        user = User(
            mobile=phone,
            signup_user_id=req.signupUserId,
            nickname=f"Player_{phone[-4:]}",
            channel=req.referrer or "7e",
            agent_id=inviter_id,
            signup_ip=client_ip,
            last_login_ip=client_ip,
        )
        session.add(user)
        try:
            session.flush()
            session.add(UserCredential(
                user_id=user.id,
                identity_type="PHONE_PASSWORD",
                identifier=phone,
                credential_hash=get_password_hash(req.pwd),
            ))
            session.add(UserCredential(
                user_id=user.id,
                identity_type="FIREBASE_PHONE",
                identifier=verification.identity,
            ))
            session.add(Wallet(user_id=user.id))
            cls._get_or_create_vip(session, user.id)
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            if constraint == "uq_users_signup_user_id":
                raise AppException(status=409, message="That user ID is already taken.",
                                   message_code="ERR_SIGNUP_USER_ID_EXISTS") from None
            if constraint not in {"ix_users_mobile", "users_mobile_key", "uk_identity_type_identifier"}:
                raise
            raise AppException(status=409, message="An account with this mobile number already exists. Please sign in.", message_code="ERR_ACCOUNT_EXISTS") from None

        return {"userId": user.id, "user_id": str(user.user_id), "signupUserId": user.signup_user_id, "mobile": phone}

    @classmethod
    def phone_login(cls, session: Session, req: PhoneLoginRequest, client_ip: str = "127.0.0.1") -> AuthResponseData:
        if req.age:
            compliance_guard.verify_age(datetime.utcnow().year - req.age)
        if req.state:
            compliance_guard.verify_jurisdiction(req.state)

        # 1. Guest Login Mode
        if req.loginType == "guest":
            guest_key = req.authKey or f"guest_{uuid.uuid4().hex[:12]}"
            stmt = select(UserCredential).where(
                UserCredential.identity_type == "GUEST_KEY",
                UserCredential.identifier == guest_key
            )
            cred = session.execute(stmt).scalars().first()
            is_reg = False
            if cred:
                user_stmt = select(User).options(selectinload(User.wallet), selectinload(User.vip_progress)).where(User.id == cred.user_id)
                user = session.execute(user_stmt).scalars().first()
                if user is None or user.role != "PLAYER" or user.status != "ACTIVE":
                    raise UnauthorizedException()
            else:
                is_reg = True
                user = User(
                    nickname=f"Guest_{uuid.uuid4().hex[:6]}",
                    is_guest=True,
                    signup_ip=client_ip,
                    last_login_ip=client_ip,
                    last_login_at=datetime.utcnow()
                )
                session.add(user)
                session.flush()
                cred = UserCredential(
                    user_id=user.id,
                    identity_type="GUEST_KEY",
                    identifier=guest_key
                )
                session.add(cred)
                wallet = Wallet(user_id=user.id)
                session.add(wallet)
                session.flush()
                cls._get_or_create_vip(session, user.id)
                session.commit()
                session.refresh(user, ["wallet", "vip_progress"])

            token = create_access_token(user.id, role=user.role, mobile=user.mobile)
            return cls._build_auth_response(user, user.wallet, user.vip_progress, token, is_reg=is_reg)

        # 2. Google OAuth Mode
        if req.loginType == "google":
            raise AppException(status=403, message="Google sign-in is temporarily unavailable.",
                message_code="ERR_GOOGLE_LOGIN_DISABLED")

        # 3. Phone / Password Login or Registration
        if not req.phone or not req.pwd:
            raise BadRequestException("Mobile number and password are required")
        submitted_phone = re.sub(r"\D", "", req.phone)
        phone = cls._normalize_phone(req.phone)
        invalid_credentials = AppException(status=400, message="Invalid mobile number or password.",
            message_code="ERR_INVALID_CREDENTIALS")

        stmt = select(User).options(selectinload(User.wallet), selectinload(User.vip_progress)).where(User.mobile.in_({phone, submitted_phone}))
        phase_started = time.perf_counter()
        user = session.execute(stmt).scalars().first()
        logger.info("auth.login phase=user_lookup duration_ms=%.1f", (time.perf_counter() - phase_started) * 1000)

        if not user:
            raise invalid_credentials
        if user.status in ["BANNED", "RESTRICTED"]:
            raise invalid_credentials

        cred_stmt = select(UserCredential).where(
            UserCredential.user_id == user.id,
            UserCredential.identity_type == "PHONE_PASSWORD"
        )
        phase_started = time.perf_counter()
        cred = session.execute(cred_stmt).scalars().first()
        logger.info("auth.login phase=credential_lookup duration_ms=%.1f", (time.perf_counter() - phase_started) * 1000)
        if not cred or not cred.credential_hash:
            raise invalid_credentials
        phase_started = time.perf_counter()
        password_valid = verify_password(req.pwd, cred.credential_hash)
        logger.info("auth.login phase=password_verify duration_ms=%.1f", (time.perf_counter() - phase_started) * 1000)
        if not password_valid:
            raise invalid_credentials
        if cred.credential_hash.startswith(("$2a$", "$2b$", "$2y$")):
            # A compare-and-update avoids overwriting a password changed during verification.
            previous = cred.credential_hash
            changed = session.execute(update(UserCredential).where(
                UserCredential.id == cred.id, UserCredential.credential_hash == previous,
            ).values(credential_hash=get_password_hash(req.pwd)))
            if changed.rowcount != 1:
                session.rollback()
                raise invalid_credentials

        user.last_login_at = datetime.utcnow()
        user.last_login_ip = client_ip
        phase_started = time.perf_counter()
        session.commit()
        logger.info("auth.login phase=login_commit duration_ms=%.1f", (time.perf_counter() - phase_started) * 1000)
        if not user.wallet:
            user.wallet = Wallet(user_id=user.id)
            session.commit()

        token = create_access_token(user.id, role=user.role, mobile=user.mobile)
        return cls._build_auth_response(user, user.wallet, user.vip_progress, token, is_reg=False)

    @classmethod
    def logout(cls, token: str, session: Session) -> bool:
        payload = decode_token(token)
        if payload:
            cls.revoke_refresh_family(session, payload.get("family_id"))
        revoke_token(token, session)
        session.commit()
        return True
