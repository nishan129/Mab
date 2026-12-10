"""Create isolated Aviator virtual wallets and an append-only ledger."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "aviator_virtual_wallets"
down_revision: Union[str, Sequence[str], None] = "d73a20b49f61"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "aviator_wallets",
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("balance_minor", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("balance_minor >= 0", name="ck_aviator_wallet_balance_nonnegative"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_table(
        "aviator_round_history",
        sa.Column("round_id", sa.Integer(), nullable=False),
        sa.Column("server_seed", sa.String(length=64), nullable=True),
        sa.Column("server_seed_hash", sa.String(length=64), nullable=False),
        sa.Column("client_seed", sa.String(length=128), nullable=False),
        sa.Column("nonce", sa.BigInteger(), nullable=False),
        sa.Column("crash_point", sa.Numeric(8, 2), nullable=True),
        sa.Column("state", sa.String(length=12), nullable=False),
        sa.Column("betting_ends_at_ms", sa.BigInteger(), nullable=False),
        sa.Column("started_at_ms", sa.BigInteger(), nullable=True),
        sa.Column("crashed_at_ms", sa.BigInteger(), nullable=True),
        sa.CheckConstraint("state IN ('BETTING', 'RUNNING', 'CRASHED')", name="ck_aviator_round_history_state"),
        sa.PrimaryKeyConstraint("round_id"),
    )
    op.create_table(
        "aviator_bet_history",
        sa.Column("bet_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("round_id", sa.Integer(), nullable=False),
        sa.Column("panel", sa.SmallInteger(), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("auto_cashout_minor", sa.BigInteger(), nullable=True),
        sa.Column("cashed_out", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("cashout_multiplier", sa.Numeric(10, 4), nullable=True),
        sa.Column("payout_minor", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("created_at_ms", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("panel IN (1, 2)", name="ck_aviator_bet_history_panel"),
        sa.CheckConstraint("amount_minor > 0", name="ck_aviator_bet_history_amount"),
        sa.CheckConstraint("status IN ('pending', 'queued', 'active', 'won', 'lost', 'cancelled')", name="ck_aviator_bet_history_status"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["round_id"], ["aviator_round_history.round_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("bet_id"),
        sa.UniqueConstraint("round_id", "user_id", "panel", name="uq_aviator_bet_history_user_round_panel"),
    )
    op.create_index("ix_aviator_bet_history_user_round", "aviator_bet_history", ["user_id", "round_id"])
    op.create_index("ix_aviator_bet_history_round_status", "aviator_bet_history", ["round_id", "status"])
    op.create_table(
        "aviator_wallet_ledger",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("round_id", sa.Integer(), nullable=False),
        sa.Column("bet_id", sa.String(length=80), nullable=False),
        sa.Column("panel", sa.SmallInteger(), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("balance_before_minor", sa.BigInteger(), nullable=False),
        sa.Column("balance_after_minor", sa.BigInteger(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=100), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("panel IN (1, 2)", name="ck_aviator_wallet_ledger_panel"),
        sa.ForeignKeyConstraint(["user_id"], ["aviator_wallets.user_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "idempotency_key", name="uq_aviator_wallet_ledger_idem"),
    )
    op.create_index("ix_aviator_wallet_ledger_user_time", "aviator_wallet_ledger", ["user_id", "created_at"])
    op.create_index("ix_aviator_wallet_ledger_round_action", "aviator_wallet_ledger", ["round_id", "action"])


def downgrade() -> None:
    op.drop_index("ix_aviator_wallet_ledger_round_action", table_name="aviator_wallet_ledger")
    op.drop_index("ix_aviator_wallet_ledger_user_time", table_name="aviator_wallet_ledger")
    op.drop_table("aviator_wallet_ledger")
    op.drop_index("ix_aviator_bet_history_round_status", table_name="aviator_bet_history")
    op.drop_index("ix_aviator_bet_history_user_round", table_name="aviator_bet_history")
    op.drop_table("aviator_bet_history")
    op.drop_table("aviator_round_history")
    op.drop_table("aviator_wallets")
