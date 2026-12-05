"""Add exchange transaction identifiers and idempotency to wallet ledger."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c34e7a219b60"
down_revision: Union[str, Sequence[str], None] = "b181109fec7f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("wallet_ledger", sa.Column("txn_uuid", sa.String(64), nullable=True))
    op.add_column("wallet_ledger", sa.Column("txn_type", sa.String(40), nullable=True))
    op.create_index("ix_wallet_ledger_txn_uuid", "wallet_ledger", ["txn_uuid"], unique=True)
    op.create_index("ix_wallet_ledger_txn_type", "wallet_ledger", ["txn_type"])
    op.create_index(
        "uq_wallet_ledger_exchange_idempotency",
        "wallet_ledger",
        ["reference_type", "reference_id", "txn_type", "user_id", "field"],
        unique=True,
        postgresql_where=sa.text("reference_type IS NOT NULL"),
        sqlite_where=sa.text("reference_type IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_wallet_ledger_exchange_idempotency", table_name="wallet_ledger")
    op.drop_index("ix_wallet_ledger_txn_type", table_name="wallet_ledger")
    op.drop_index("ix_wallet_ledger_txn_uuid", table_name="wallet_ledger")
    op.drop_column("wallet_ledger", "txn_type")
    op.drop_column("wallet_ledger", "txn_uuid")
