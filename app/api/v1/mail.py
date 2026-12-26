import time
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import select, func

from app.core.rate_limits import account_budget
from app.database import get_db
from app.models.user import User
from app.models.wallet import WalletEntryType
from app.services.wallet_ledger_service import WalletLedgerService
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
    stmt = select(MailMessage).where(MailMessage.id == req.mailId, MailMessage.user_id == current_user.id)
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


@router.post("/api/account/claimMailReward", dependencies=[account_budget("reward")])
def claim_mail_reward(
    req: ClaimMailRewardRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    stmt = select(MailMessage).where(MailMessage.id == req.mailId,
        (MailMessage.user_id == current_user.id) | MailMessage.user_id.is_(None)
    ).with_for_update().execution_options(populate_existing=True)
    mail = db.execute(stmt).scalars().first()
    if not mail:
        raise BadRequestException("Mail not found")
    if mail.is_reward_claimed:
        raise BadRequestException("Reward already claimed")
    if not mail.reward_amount or mail.reward_amount <= 0:
        raise BadRequestException("No reward attached to this mail")

    amount = mail.reward_amount
    wallet = WalletLedgerService.lock_for_user(db, current_user.id)
    WalletLedgerService.credit(db, wallet.id, "bonus_balance", amount, WalletEntryType.BONUS_CREDIT,
        f"mail:{mail.id}", "MAIL_REWARD", str(mail.id))
    mail.is_reward_claimed = True
    mail.is_read = True

    db.commit()
    return success_response(data={"rewardAmount": float(amount)}, message=f"Claimed ₹{amount:.2f} bonus reward!")


@router.post("/api/col/item", dependencies=[account_budget("reward")])
def claim_bag_item(
    req: ClaimItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    stmt = select(UserBagItem).where(
        UserBagItem.item_unique_id == req.itemUniqueId,
        UserBagItem.user_id == current_user.id
    ).with_for_update().execution_options(populate_existing=True)
    item = db.execute(stmt).scalars().first()
    if not item:
        raise BadRequestException("Item not found in inventory bag")
    if item.is_claimed:
        raise BadRequestException("Item has already been claimed")

    val = item.value
    if val:
        wallet = WalletLedgerService.lock_for_user(db, current_user.id)
        WalletLedgerService.credit(db, wallet.id, "bonus_balance", val, WalletEntryType.BONUS_CREDIT,
            f"bag:{item.id}", "BAG_ITEM", str(item.id))
    item.is_claimed = True
    db.commit()

    return success_response(data={"claimedValue": float(val)}, message=f"Item {item.item_name} claimed successfully!")
