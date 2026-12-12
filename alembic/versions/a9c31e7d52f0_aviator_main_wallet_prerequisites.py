"""Add Aviator main-wallet rollout prerequisites without changing behavior."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a9c31e7d52f0"
down_revision: Union[str, Sequence[str], None] = ("dd84f33385af", "3b_aviator_projection_safety")
branch_labels = None
depends_on = None


OLD_ENTRY_TYPES = (
    "BET_DEBIT", "BET_PAYOUT", "BET_REFUND", "WITHDRAW_RESERVE", "WITHDRAW_RELEASE",
    "CONTEST_ENTRY", "DEPOSIT", "ADMIN_ADJUST", "BONUS_CREDIT", "PROMOTION_CREDIT",
    "GULLAK_DEPOSIT", "GULLAK_RELEASE", "WITHDRAW_FINALIZE", "OPENING_BALANCE",
    "EXCHANGE_ORDER_RESERVE", "EXCHANGE_ORDER_RELEASE", "EXCHANGE_MATCH_REFUND",
    "EXCHANGE_SETTLEMENT_WIN", "EXCHANGE_SETTLEMENT_LOSS", "EXCHANGE_VOID_REFUND",
    "EXCHANGE_COMMISSION",
)
AVIATOR_ENTRY_TYPES = ("AVIATOR_BET_DEBIT", "AVIATOR_BET_REFUND", "AVIATOR_BET_PAYOUT")


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        # Fail quickly instead of waiting behind a long-running wallet transaction.
        op.execute(sa.text("SET LOCAL lock_timeout = '5s'"))

    duplicates = bind.execute(sa.text("""
        SELECT reference_type, reference_id, entry_type, COUNT(*) AS row_count
        FROM wallet_ledger
        WHERE reference_type IS NOT NULL AND reference_id IS NOT NULL
        GROUP BY reference_type, reference_id, entry_type
        HAVING COUNT(*) > 1
        ORDER BY reference_type, reference_id, entry_type
        LIMIT 10
    """)).mappings().all()
    if duplicates:
        details = ", ".join(
            f"({row['reference_type']}, {row['reference_id']}, {row['entry_type']}) x{row['row_count']}"
            for row in duplicates
        )
        raise RuntimeError(f"Cannot add wallet ledger reference uniqueness: duplicate {details}")

    allowed = OLD_ENTRY_TYPES + AVIATOR_ENTRY_TYPES
    allowed_check = "entry_type IN (" + ",".join(repr(value) for value in allowed) + ")"
    if bind.dialect.name == "postgresql":
        op.execute(sa.text(f"ALTER TABLE wallet_ledger ADD CONSTRAINT ck_wallet_ledger_entry_type_new "
            f"CHECK ({allowed_check}) NOT VALID"))
        op.drop_constraint("ck_wallet_ledger_entry_type", "wallet_ledger", type_="check")
        op.execute(sa.text("ALTER TABLE wallet_ledger RENAME CONSTRAINT "
            "ck_wallet_ledger_entry_type_new TO ck_wallet_ledger_entry_type"))
        op.execute(sa.text("ALTER TABLE wallet_ledger VALIDATE CONSTRAINT ck_wallet_ledger_entry_type"))
    else:
        with op.batch_alter_table("wallet_ledger") as batch:
            batch.drop_constraint("ck_wallet_ledger_entry_type", type_="check")
            batch.create_check_constraint("ck_wallet_ledger_entry_type", allowed_check)
    op.create_index("uq_wallet_ledger_reference_entry_kind", "wallet_ledger",
        ["reference_type", "reference_id", "entry_type"], unique=True,
        postgresql_where=sa.text("reference_type IS NOT NULL AND reference_id IS NOT NULL"),
        sqlite_where=sa.text("reference_type IS NOT NULL AND reference_id IS NOT NULL"))

    op.add_column("aviator_bets", sa.Column("wallet_mode", sa.String(length=8),
        nullable=False, server_default="legacy"))
    with op.batch_alter_table("aviator_bets") as batch:
        batch.create_check_constraint("ck_aviator_bet_wallet_mode", "wallet_mode IN ('legacy', 'main')")


def downgrade() -> None:
    bind = op.get_bind()
    used = bind.execute(sa.text("""
        SELECT entry_type, COUNT(*) AS row_count FROM wallet_ledger
        WHERE entry_type IN ('AVIATOR_BET_DEBIT', 'AVIATOR_BET_REFUND', 'AVIATOR_BET_PAYOUT')
        GROUP BY entry_type LIMIT 1
    """)).first()
    if used:
        raise RuntimeError(
            "Cannot downgrade Aviator wallet ledger types while Aviator entries exist; "
            "retain the migration and roll back application code first"
        )
    with op.batch_alter_table("aviator_bets") as batch:
        batch.drop_constraint("ck_aviator_bet_wallet_mode", type_="check")
        batch.drop_column("wallet_mode")
    op.drop_index("uq_wallet_ledger_reference_entry_kind", table_name="wallet_ledger")
    old_check = "entry_type IN (" + ",".join(repr(value) for value in OLD_ENTRY_TYPES) + ")"
    if bind.dialect.name == "postgresql":
        op.execute(sa.text(f"ALTER TABLE wallet_ledger ADD CONSTRAINT ck_wallet_ledger_entry_type_old "
            f"CHECK ({old_check}) NOT VALID"))
        op.drop_constraint("ck_wallet_ledger_entry_type", "wallet_ledger", type_="check")
        op.execute(sa.text("ALTER TABLE wallet_ledger RENAME CONSTRAINT "
            "ck_wallet_ledger_entry_type_old TO ck_wallet_ledger_entry_type"))
        op.execute(sa.text("ALTER TABLE wallet_ledger VALIDATE CONSTRAINT ck_wallet_ledger_entry_type"))
    else:
        with op.batch_alter_table("wallet_ledger") as batch:
            batch.drop_constraint("ck_wallet_ledger_entry_type", type_="check")
            batch.create_check_constraint("ck_wallet_ledger_entry_type", old_check)
