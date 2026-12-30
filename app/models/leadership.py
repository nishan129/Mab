from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, Column, DateTime, String

from app.model_base import Base


class LeadershipEpoch(Base):
    __tablename__ = "leadership_epochs"

    role = Column(String(32), primary_key=True)
    epoch = Column(BigInteger, nullable=False, default=0, server_default="0")
    holder_id = Column(String(100), nullable=True)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (
        CheckConstraint("role IN ('lottery', 'cricket')", name="ck_leadership_epochs_role"),
        CheckConstraint("epoch >= 0", name="ck_leadership_epochs_epoch_nonnegative"),
    )
