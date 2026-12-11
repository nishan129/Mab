"""Add transactional outbox events."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "2a_outbox_events"
down_revision: Union[str, Sequence[str], None] = "aviator_virtual_wallets"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "outbox_events",
        sa.Column("event_id", sa.String(length=36), nullable=False),
        sa.Column("aggregate_type", sa.String(length=100), nullable=False),
        sa.Column("aggregate_id", sa.String(length=100), nullable=False),
        sa.Column("event_type", sa.String(length=100), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("available_at", sa.DateTime(), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="pending", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_error", sa.String(length=500), nullable=True),
        sa.Column("dedup_key", sa.String(length=255), nullable=False),
        sa.CheckConstraint("status IN ('pending', 'sent', 'failed')", name="ck_outbox_events_status"),
        sa.CheckConstraint("attempts >= 0", name="ck_outbox_events_attempts_nonnegative"),
        sa.PrimaryKeyConstraint("event_id"),
        sa.UniqueConstraint("dedup_key", name="uq_outbox_events_dedup_key"),
    )
    op.create_index(
        "ix_outbox_events_status_available_created",
        "outbox_events",
        ["status", "available_at", "created_at"],
    )
    op.create_index(
        "ix_outbox_events_status_created", "outbox_events", ["status", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_outbox_events_status_created", table_name="outbox_events")
    op.drop_index("ix_outbox_events_status_available_created", table_name="outbox_events")
    op.drop_table("outbox_events")
