import time
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, selectinload
from sqlalchemy import select, delete

from app.database import get_db
from app.models.user import User, UserCredential
from app.models.wallet import Wallet
from app.models.vip import UserVipProgress
from app.models.inventory import UserBagItem, UserFavorite
from app.schemas.common import success_response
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

router = APIRouter(prefix="/account", tags=["User Profile & Account"])


@router.post("/info")
def get_account_info(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    stmt = (
        select(User)
        .options(selectinload(User.wallet), selectinload(User.vip_progress))
        .where(User.id == current_user.id)
    )
    user = db.execute(stmt).scalars().first()

    wallet = user.wallet
    vip = user.vip_progress

    data = {
        "userId": user.id,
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

    if len(req.newPwd) < 6:
        raise BadRequestException("New password must be at least 6 characters")

    cred.credential_hash = get_password_hash(req.newPwd)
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


@router.post("/bind/phone")
def bind_phone(
    req: BindPhoneRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    phone = str(req.phone).strip()
    existing_stmt = select(User).where(User.mobile == phone, User.id != current_user.id)
    existing = db.execute(existing_stmt).scalars().first()
    if existing:
        raise BadRequestException("Mobile number is already bound to another account")

    current_user.mobile = phone
    current_user.is_guest = False
    db.commit()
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    wallet_stmt = select(Wallet).where(Wallet.user_id == current_user.id)
    wallet = db.execute(wallet_stmt).scalars().first()
    if not wallet or float(wallet.gullak_balance) <= 0:
        return success_response(data={"claimed": 0.0}, message="Gullak piggy bank is empty")

    claimed = float(wallet.gullak_balance)
    wallet.cash_balance = float(wallet.cash_balance) + claimed
    wallet.gullak_balance = 0.00
    db.commit()

    return success_response(data={"claimed": claimed}, message=f"Claimed ₹{claimed:.2f} from Gullak!")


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
