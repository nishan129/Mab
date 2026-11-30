"""Create wallet ledger rows (no data backfill)."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b5d7710f9a31"
down_revision: Union[str, Sequence[str], None] = "f731d0c9a2b1"
branch_labels = None
depends_on = None

ENTRY_TYPES = (
    "BET_DEBIT", "BET_PAYOUT", "BET_REFUND", "WITHDRAW_RESERVE", "WITHDRAW_RELEASE",
    "CONTEST_ENTRY", "DEPOSIT", "ADMIN_ADJUST", "BONUS_CREDIT", "PROMOTION_CREDIT",
    "GULLAK_DEPOSIT", "GULLAK_RELEASE", "WITHDRAW_FINALIZE", "OPENING_BALANCE",
)


def upgrade() -> None:
    op.create_table(
        "wallet_ledger",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("wallet_id", sa.Integer(), sa.ForeignKey("wallets.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("transaction_id", sa.String(100), nullable=False),
        sa.Column("field", sa.String(40), nullable=False),
        sa.Column("entry_type", sa.String(40), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("balance_before", sa.Numeric(18, 2), nullable=False),
        sa.Column("balance_after", sa.Numeric(18, 2), nullable=False),
        sa.Column("reference_type", sa.String(50), nullable=True),
        sa.Column("reference_id", sa.String(100), nullable=True),
        sa.Column("idempotency_key", sa.String(160), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("wallet_id", "idempotency_key", "field", name="uq_wallet_ledger_idempotency_field"),
        sa.UniqueConstraint("transaction_id", "field", name="uq_wallet_ledger_transaction_field"),
        sa.CheckConstraint("entry_type IN (" + ",".join(repr(value) for value in ENTRY_TYPES) + ")", name="ck_wallet_ledger_entry_type"),
    )
    op.create_index("ix_wallet_ledger_user_id", "wallet_ledger", ["user_id"])
    op.create_index("ix_wallet_ledger_wallet_id", "wallet_ledger", ["wallet_id"])
    op.create_index("ix_wallet_ledger_transaction_id", "wallet_ledger", ["transaction_id"])
    op.create_index("ix_wallet_ledger_created_at", "wallet_ledger", ["created_at"])


def downgrade() -> None:
    op.drop_table("wallet_ledger")
