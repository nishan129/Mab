"""Shared daily entitlement for wallet-backed promotions."""

from datetime import date, datetime, timezone

from fastapi import HTTPException
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.activity import DailyRewardClaim


def utc_day() -> date:
    return datetime.now(timezone.utc).date()


def claim_daily_reward(db: Session, user_id: int, reward: str, claim_day: date) -> None:
    """Reserve the entitlement in the same transaction as the draw and any credit."""
    statement = insert(DailyRewardClaim).values(user_id=user_id, reward=reward, claim_day=claim_day)
    claimed = db.scalar(statement.on_conflict_do_nothing(
        index_elements=[DailyRewardClaim.user_id, DailyRewardClaim.reward, DailyRewardClaim.claim_day],
    ).returning(DailyRewardClaim.user_id))
    if claimed is None:
        raise HTTPException(status_code=409, detail="You already claimed this reward today (UTC)")
