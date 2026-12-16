"""Add wallet operation request hashes and explicit holds."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a17c4e9b20d1"
down_revision: Union[str, Sequence[str], None] = "e12b3f6a9c40"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    duplicates = bind.execute(sa.text("""
        SELECT wallet_id, idempotency_key, COUNT(*)
        FROM wallet_ledger WHERE idempotency_key IS NOT NULL
        GROUP BY wallet_id, idempotency_key, field HAVING COUNT(*) > 1 LIMIT 1
    """)).first()
    if duplicates:
        raise RuntimeError("Duplicate wallet ledger idempotency rows prevent wallet core migration")
    op.add_column("wallet_ledger", sa.Column("request_hash", sa.String(64), nullable=True))
    op.create_table("wallet_holds",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("wallet_id", sa.Integer(), sa.ForeignKey("wallets.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("field", sa.String(40), nullable=False),
        sa.Column("status", sa.String(12), nullable=False, server_default="ACTIVE"),
        sa.Column("idempotency_key", sa.String(160), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("reference_type", sa.String(50)),
        sa.Column("reference_id", sa.String(100)),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("amount > 0", name="ck_wallet_holds_positive_amount"),
        sa.CheckConstraint("status IN ('ACTIVE','SETTLED','RELEASED')", name="ck_wallet_holds_status"),
        sa.UniqueConstraint("wallet_id", "idempotency_key", name="uq_wallet_holds_idempotency"))
    op.create_index("ix_wallet_holds_wallet_id", "wallet_holds", ["wallet_id"])
    op.create_index("ix_wallet_holds_user_id", "wallet_holds", ["user_id"])
    op.drop_constraint("ck_wallet_ledger_entry_type", "wallet_ledger", type_="check")
    op.create_check_constraint("ck_wallet_ledger_entry_type", "wallet_ledger",
        "entry_type IN (" + ",".join(repr(value) for value in (
            "BET_DEBIT","BET_PAYOUT","BET_REFUND","WITHDRAW_RESERVE","WITHDRAW_RELEASE",
            "CONTEST_ENTRY","DEPOSIT","ADMIN_ADJUST","BONUS_CREDIT","PROMOTION_CREDIT",
            "GULLAK_DEPOSIT","GULLAK_RELEASE","WITHDRAW_FINALIZE","OPENING_BALANCE",
            "EXCHANGE_ORDER_RESERVE","EXCHANGE_ORDER_RELEASE","EXCHANGE_MATCH_REFUND",
            "EXCHANGE_SETTLEMENT_WIN","EXCHANGE_SETTLEMENT_LOSS","EXCHANGE_VOID_REFUND",
            "EXCHANGE_COMMISSION","AVIATOR_BET_DEBIT","AVIATOR_BET_REFUND","AVIATOR_BET_PAYOUT",
            "FANTASY_PRIZE")) + ")")


def downgrade() -> None:
    op.drop_constraint("ck_wallet_ledger_entry_type", "wallet_ledger", type_="check")
    op.create_check_constraint("ck_wallet_ledger_entry_type", "wallet_ledger",
        "entry_type IN ('BET_DEBIT','BET_PAYOUT','BET_REFUND','WITHDRAW_RESERVE','WITHDRAW_RELEASE',"
        "'CONTEST_ENTRY','DEPOSIT','ADMIN_ADJUST','BONUS_CREDIT','PROMOTION_CREDIT','GULLAK_DEPOSIT',"
        "'GULLAK_RELEASE','WITHDRAW_FINALIZE','OPENING_BALANCE','EXCHANGE_ORDER_RESERVE',"
        "'EXCHANGE_ORDER_RELEASE','EXCHANGE_MATCH_REFUND','EXCHANGE_SETTLEMENT_WIN',"
        "'EXCHANGE_SETTLEMENT_LOSS','EXCHANGE_VOID_REFUND','EXCHANGE_COMMISSION','AVIATOR_BET_DEBIT',"
        "'AVIATOR_BET_REFUND','AVIATOR_BET_PAYOUT')")
    op.drop_index("ix_wallet_holds_user_id", table_name="wallet_holds")
    op.drop_index("ix_wallet_holds_wallet_id", table_name="wallet_holds")
    op.drop_table("wallet_holds")
    op.drop_column("wallet_ledger", "request_hash")
