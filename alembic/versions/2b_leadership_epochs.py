"""Add durable fencing epochs for lottery and cricket leadership."""
from typing import Sequence, Union
from datetime import datetime

from alembic import op
import sqlalchemy as sa


revision: str = "2b_leadership_epochs"
down_revision: Union[str, Sequence[str], None] = "2a_outbox_events"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "leadership_epochs",
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("epoch", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("holder_id", sa.String(length=100), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("role IN ('lottery', 'cricket')", name="ck_leadership_epochs_role"),
        sa.CheckConstraint("epoch >= 0", name="ck_leadership_epochs_epoch_nonnegative"),
        sa.PrimaryKeyConstraint("role"),
    )
    leadership_epochs = sa.table(
        "leadership_epochs",
        sa.column("role", sa.String(length=32)),
        sa.column("epoch", sa.BigInteger()),
        sa.column("holder_id", sa.String(length=100)),
        sa.column("updated_at", sa.DateTime()),
    )
    op.bulk_insert(leadership_epochs, [
        {"role": "lottery", "epoch": 0, "holder_id": None, "updated_at": datetime.utcnow()},
        {"role": "cricket", "epoch": 0, "holder_id": None, "updated_at": datetime.utcnow()},
    ])


def downgrade() -> None:
    op.drop_table("leadership_epochs")
