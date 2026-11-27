import time
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import select, func

from app.database import get_db
from app.models.user import User
from app.models.wallet import Wallet
from app.models.inventory import MailMessage, UserBagItem
from app.schemas.common import success_response
from app.schemas.mail_bag import MailListRequest, ReadMailRequest, ClaimMailRewardRequest
from app.schemas.user import ClaimItemRequest
from app.core.dependencies import get_current_user
from app.core.exceptions import BadRequestException

router = APIRouter(prefix="", tags=["Mail & Notifications"])


@router.post("/api/mail/vt/list")
def get_mail_list(
    req: MailListRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    offset = (req.page - 1) * req.pageSize
    stmt = (
        select(MailMessage)
        .where((MailMessage.user_id == current_user.id) | (MailMessage.user_id == None))
        .order_by(MailMessage.created_at.desc())
        .offset(offset)
        .limit(req.pageSize)
    )
    mails = db.execute(stmt).scalars().all()
    data = [
        {
            "mailId": m.id,
            "title": m.title,
            "content": m.content,
            "rewardAmount": float(m.reward_amount),
            "isRewardClaimed": m.is_reward_claimed,
            "isRead": m.is_read,
            "createTime": int(m.created_at.timestamp() * 1000) if m.created_at else int(time.time() * 1000)
        }
        for m in mails
    ]
    return success_response(data={"list": data, "page": req.page, "pageSize": req.pageSize})


@router.post("/api/mail/read")
def mark_mail_read(
    req: ReadMailRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    stmt = select(MailMessage).where(MailMessage.id == req.mailId)
    mail = db.execute(stmt).scalars().first()
    if mail:
        mail.is_read = True
        db.commit()
    return success_response(message="Mail marked as read")


@router.post("/api/mail/urc")
def get_unread_count(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    stmt = select(func.count(MailMessage.id)).where(
        ((MailMessage.user_id == current_user.id) | (MailMessage.user_id == None)) &
        (MailMessage.is_read == False)
    )
    count = db.execute(stmt).scalar() or 0
    return success_response(data={"unreadCount": count})


@router.post("/api/account/claimMailReward")
def claim_mail_reward(
    req: ClaimMailRewardRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    stmt = select(MailMessage).where(MailMessage.id == req.mailId)
    mail = db.execute(stmt).scalars().first()
    if not mail:
        raise BadRequestException("Mail not found")
    if mail.is_reward_claimed:
        raise BadRequestException("Reward already claimed")
    if float(mail.reward_amount) <= 0:
        raise BadRequestException("No reward attached to this mail")

    amount = float(mail.reward_amount)
    mail.is_reward_claimed = True
    mail.is_read = True

    wallet_stmt = select(Wallet).where(Wallet.user_id == current_user.id)
    wallet = db.execute(wallet_stmt).scalars().first()
    if wallet:
        wallet.bonus_balance = float(wallet.bonus_balance) + amount
        db.commit()

    return success_response(data={"rewardAmount": amount}, message=f"Claimed ₹{amount:.2f} bonus reward!")


@router.post("/api/col/item")
def claim_bag_item(
    req: ClaimItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    stmt = select(UserBagItem).where(
        UserBagItem.item_unique_id == req.itemUniqueId,
        UserBagItem.user_id == current_user.id
    )
    item = db.execute(stmt).scalars().first()
    if not item:
        raise BadRequestException("Item not found in inventory bag")
    if item.is_claimed:
        raise BadRequestException("Item has already been claimed")

    item.is_claimed = True
    val = float(item.value)

    wallet_stmt = select(Wallet).where(Wallet.user_id == current_user.id)
    wallet = db.execute(wallet_stmt).scalars().first()
    if wallet:
        wallet.bonus_balance = float(wallet.bonus_balance) + val
        db.commit()

    return success_response(data={"claimedValue": val}, message=f"Item {item.item_name} claimed successfully!")
