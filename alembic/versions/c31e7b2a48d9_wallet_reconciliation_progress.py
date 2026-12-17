"""Persist the wallet reconciliation scan position across cron invocations."""
from alembic import op
import sqlalchemy as sa


revision = "c31e7b2a48d9"
down_revision = "b20d6a1f37c8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "wallet_reconciliation_progress",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("cursor_wallet_id", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("pass_max_id", sa.Integer(), nullable=True),
        sa.Column("pass_total", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("pass_checked", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("last_full_pass_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("id = 1", name="ck_wallet_reconciliation_singleton"),
    )


def downgrade() -> None:
    op.drop_table("wallet_reconciliation_progress")
