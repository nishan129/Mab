"""Allow one ledger row per referenced balance bucket."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e12b3f6a9c40"
down_revision: Union[str, Sequence[str], None] = "d2a7f91c4b60"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_index("uq_wallet_ledger_reference_entry_kind", table_name="wallet_ledger")
    op.create_index(
        "uq_wallet_ledger_reference_entry_kind",
        "wallet_ledger",
        ["reference_type", "reference_id", "entry_type", "field"],
        unique=True,
        postgresql_where=sa.text("reference_type IS NOT NULL AND reference_id IS NOT NULL"),
        sqlite_where=sa.text("reference_type IS NOT NULL AND reference_id IS NOT NULL"),
    )


def downgrade() -> None:
    bind = op.get_bind()
    multiple_buckets = bind.execute(sa.text("""
        SELECT reference_type, reference_id, entry_type
        FROM wallet_ledger
        WHERE reference_type IS NOT NULL AND reference_id IS NOT NULL
        GROUP BY reference_type, reference_id, entry_type
        HAVING COUNT(DISTINCT field) > 1
        LIMIT 1
    """)).first()
    if multiple_buckets:
        raise RuntimeError(
            "Cannot restore reference uniqueness without field while a referenced transaction "
            "has ledger entries for multiple wallet buckets"
        )
    op.drop_index("uq_wallet_ledger_reference_entry_kind", table_name="wallet_ledger")
    op.create_index(
        "uq_wallet_ledger_reference_entry_kind",
        "wallet_ledger",
        ["reference_type", "reference_id", "entry_type"],
        unique=True,
        postgresql_where=sa.text("reference_type IS NOT NULL AND reference_id IS NOT NULL"),
        sqlite_where=sa.text("reference_type IS NOT NULL AND reference_id IS NOT NULL"),
    )
