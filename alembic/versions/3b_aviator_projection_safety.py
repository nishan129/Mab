"""Add durable Aviator epochs and event projection deduplication."""
from datetime import datetime
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "3b_aviator_projection_safety"
down_revision: Union[str, Sequence[str], None] = "2c_idempotency_contract"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "aviator_engine_epoch",
        sa.Column("id", sa.SmallInteger(), nullable=False),
        sa.Column("epoch", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("id = 1", name="ck_aviator_engine_epoch_singleton"),
        sa.CheckConstraint("epoch >= 0", name="ck_aviator_engine_epoch_nonnegative"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.execute(sa.text("INSERT INTO aviator_engine_epoch (id, epoch, updated_at) VALUES (1, 0, :now)")
        .bindparams(now=datetime.utcnow()))
    op.create_table(
        "aviator_projection_events",
        sa.Column("event_id", sa.String(length=128), nullable=False),
        sa.Column("stream_id", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("epoch", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("projected_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("status IN ('projected', 'stale_epoch', 'ignored')",
                           name="ck_aviator_projection_events_status"),
        sa.PrimaryKeyConstraint("event_id"),
        sa.UniqueConstraint("stream_id", name="uq_aviator_projection_events_stream_id"),
    )
    op.create_index("ix_aviator_projection_events_epoch_status", "aviator_projection_events",
                    ["epoch", "status"])


def downgrade() -> None:
    op.drop_index("ix_aviator_projection_events_epoch_status", table_name="aviator_projection_events")
    op.drop_table("aviator_projection_events")
    op.drop_table("aviator_engine_epoch")
