"""Add durable Aviator wallet repair attempts and Redis stream anchor."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c8f24e1d6a90"
down_revision: Union[str, Sequence[str], None] = "b21e8a7f4c30"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("aviator_engine_epoch", sa.Column("wallet_stream_anchor", sa.String(160), nullable=True))
    op.create_table("aviator_wallet_repairs",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("case_type", sa.String(24), nullable=False),
        sa.Column("bet_id", sa.BigInteger(), nullable=False),
        sa.Column("event_id", sa.String(128), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("first_seen_at", sa.DateTime(), nullable=False),
        sa.Column("last_attempt_at", sa.DateTime(), nullable=True),
        sa.Column("next_attempt_at", sa.DateTime(), nullable=False),
        sa.Column("last_error", sa.String(500), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("case_type", "bet_id", name="uq_aviator_wallet_repair_case_bet"),
        sa.CheckConstraint("case_type IN ('registration', 'cancel_refund', 'cashout_credit')",
            name="ck_aviator_wallet_repair_case"),
        sa.CheckConstraint("attempt_count >= 0", name="ck_aviator_wallet_repair_attempts"),
    )
    op.create_index("ix_aviator_wallet_repair_due", "aviator_wallet_repairs",
        ["completed_at", "next_attempt_at"])


def downgrade() -> None:
    op.drop_index("ix_aviator_wallet_repair_due", table_name="aviator_wallet_repairs")
    op.drop_table("aviator_wallet_repairs")
    op.drop_column("aviator_engine_epoch", "wallet_stream_anchor")
