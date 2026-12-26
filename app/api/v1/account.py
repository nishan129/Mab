import time
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session, selectinload
from sqlalchemy import select, delete
from sqlalchemy.exc import IntegrityError

from app.api.v1.auth import _require_turnstile
from app.database import get_db
from app.models.user import User, UserCredential
from app.services.wallet_service import WalletService
from app.models.vip import UserVipProgress
from app.models.inventory import UserBagItem, UserFavorite
from app.schemas.common import success_response
from app.schemas.auth import SendSmsRequest
from app.schemas.user import (
    UpdateNameRequest,
    UpdateEmailRequest,
    UpdatePasswordRequest,
    UpdateHeadRequest,
    BindPhoneRequest,
    FavoriteGameRequest
)
from app.core.dependencies import get_current_user
from app.core.security import verify_password, get_password_hash
from app.core.exceptions import BadRequestException
from app.services.auth_service import AuthService
from app.services.sms_verification import (
    OTP_TTL_SECONDS, binding_scope, consume_code, require_sms_enabled, send_code,
)

router = APIRouter(prefix="/account", tags=["User Profile & Account"])


@router.post("/info")
def get_account_info(
    current_user: User = Depends(get_current_user)
):
    user = current_user

    wallet = user.wallet
    vip = user.vip_progress

    data = {
        "userId": user.id,
        "user_id": str(user.user_id),
        "mobile": user.mobile,
        "email": user.email,
        "nickName": user.nickname or f"Player_{user.id}",
        "head": user.avatar_id or "1",
        "status": user.status,
        "role": user.role,
        "aid": str(user.agent_id) if user.agent_id else None,
        "createTime": int(user.created_at.timestamp() * 1000) if user.created_at else int(time.time() * 1000),
        "info": {
            "balance": float(wallet.cash_balance + wallet.bonus_balance) if wallet else 0.0,
            "cash": float(wallet.cash_balance) if wallet else 0.0,
            "bonus": float(wallet.bonus_balance) if wallet else 0.0,
            "deposit": float(wallet.deposit_balance) if wallet else 0.0,
            "wagerReq": float(wallet.wager_requirement) if wallet else 0.0,
            "gullak": float(wallet.gullak_balance) if wallet else 0.0,
            "vip": {
                "vipLevel": vip.current_level if vip else 1,
                "experience": int(vip.current_experience) if vip else 0,
                "dailyCashBack": 0.5,
                "monthlyCashBack": 1.0
            }
        }
    }
    return success_response(data=data)


@router.post("/md/name")
def update_nickname(
    req: UpdateNameRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    new_name = req.name.strip()
    if len(new_name) < 2 or len(new_name) > 30:
        raise BadRequestException("Nickname must be between 2 and 30 characters")
    current_user.nickname = new_name
    db.commit()
    return success_response(data={"name": new_name}, message="Display name updated")


@router.post("/md/email")
def update_email(
    req: UpdateEmailRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    current_user.email = req.email.strip()
    db.commit()
    return success_response(data={"email": current_user.email}, message="Email updated")


@router.post("/md/passwd")
def update_password(
    req: UpdatePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    stmt = select(UserCredential).where(
        UserCredential.user_id == current_user.id,
        UserCredential.identity_type == "PHONE_PASSWORD"
    )
    cred = db.execute(stmt).scalars().first()
    if not cred or not cred.credential_hash:
        raise BadRequestException("No password configured for this account")

    if not verify_password(req.oldPwd, cred.credential_hash):
        raise BadRequestException("Incorrect current password")

    cred.credential_hash = get_password_hash(req.newPwd)
    AuthService.revoke_refresh_family(db, getattr(current_user, "auth_family_id", None))
    db.commit()
    return success_response(message="Password changed successfully")


@router.post("/update/head")
def update_avatar(
    req: UpdateHeadRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    current_user.avatar_id = req.head
    db.commit()
    return success_response(data={"head": current_user.avatar_id}, message="Avatar updated")


@router.post("/bind/phone/send")
def send_bind_phone_code(
    req: SendSmsRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_sms_enabled()
    _require_turnstile(req.turnstileToken, required=True)
    if current_user.mobile:
        raise HTTPException(status_code=409, detail="A phone number is already bound to this account")
    phone = AuthService._normalize_phone(req.phone)
    send_code(db, phone, binding_scope(current_user.id), request.client.host if request.client else "unknown")
    return success_response(data={"status": "SENT", "expiresIn": OTP_TTL_SECONDS})


@router.post("/bind/phone")
def bind_phone(
    req: BindPhoneRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    require_sms_enabled()
    _require_turnstile(req.turnstileToken, required=True)
    phone = AuthService._normalize_phone(req.phone)
    user_id = current_user.id
    consume_code(db, phone, binding_scope(user_id), req.code, request.client.host if request.client else "unknown")
    user = db.scalar(select(User).where(User.id == user_id).with_for_update().execution_options(populate_existing=True))
    if user is None or user.status != "ACTIVE" or user.mobile:
        db.rollback()
        raise HTTPException(status_code=409, detail="A phone number cannot be bound to this account")
    user.mobile = phone
    user.is_guest = False
    db.execute(delete(UserCredential).where(
        UserCredential.user_id == user_id, UserCredential.identity_type == "GUEST_KEY",
    ))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A phone number cannot be bound to this account") from None
    return success_response(data={"mobile": phone}, message="Mobile bound successfully")


@router.post("/bag")
def get_bag_items(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    stmt = select(UserBagItem).where(UserBagItem.user_id == current_user.id, UserBagItem.is_claimed == False)
    items = db.execute(stmt).scalars().all()
    data = [
        {
            "itemUniqueId": i.item_unique_id,
            "itemId": i.item_id,
            "itemName": i.item_name,
            "value": float(i.value),
            "isClaimed": i.is_claimed,
            "expireTime": int(i.expire_time.timestamp() * 1000) if i.expire_time else None
        }
        for i in items
    ]
    return success_response(data={"items": data, "totalCount": len(data)})


@router.post("/get/gullak")
def claim_gullak_piggy_bank(
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    result = WalletService.claim_gullak(db, current_user.id, idempotency_key)
    claimed = result["claimed"]
    message = f"Claimed ₹{claimed:.2f} from Gullak!" if claimed else "Gullak piggy bank is empty"
    return success_response(data=result, message=message)


@router.post("/add/favorite")
def add_favorite(
    req: FavoriteGameRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    stmt = select(UserFavorite).where(UserFavorite.user_id == current_user.id, UserFavorite.game_id == req.gameId)
    fav = db.execute(stmt).scalars().first()
    if not fav:
        fav = UserFavorite(user_id=current_user.id, game_id=req.gameId)
        db.add(fav)
        db.commit()
    return success_response(message="Game added to favorites")


@router.post("/del/favorite")
def del_favorite(
    req: FavoriteGameRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    stmt = delete(UserFavorite).where(UserFavorite.user_id == current_user.id, UserFavorite.game_id == req.gameId)
    db.execute(stmt)
    db.commit()
    return success_response(message="Game removed from favorites")


@router.post("/favorite/list")
def list_favorites(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    stmt = select(UserFavorite).where(UserFavorite.user_id == current_user.id)
    favs = db.execute(stmt).scalars().all()
    return success_response(data=[f.game_id for f in favs])


@router.post("/security/set-withdraw-pin")
def set_withdraw_pin(
    pin: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    pin_clean = pin.strip()
    if len(pin_clean) != 6 or not pin_clean.isdigit():
        raise BadRequestException("Withdrawal PIN must be exactly 6 numerical digits")

    current_user.withdraw_pin = get_password_hash(pin_clean)
    db.commit()
    return success_response(message="6-digit withdrawal security PIN set successfully")
