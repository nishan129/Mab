"""Extend legacy idempotency records with scoped command keys and expiry."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "2c_idempotency_contract"
down_revision: Union[str, Sequence[str], None] = "2b_leadership_epochs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("idempotency_records", sa.Column("user_id", sa.BigInteger(), nullable=True))
    op.add_column("idempotency_records", sa.Column("command_type", sa.String(length=64), nullable=True))
    op.add_column("idempotency_records", sa.Column("idempotency_key", sa.String(length=128), nullable=True))
    op.add_column("idempotency_records", sa.Column("status", sa.String(length=20), nullable=True))
    op.add_column("idempotency_records", sa.Column("expires_at", sa.DateTime(), nullable=True))
    op.create_foreign_key("fk_idempotency_records_user_id_users", "idempotency_records", "users",
                          ["user_id"], ["id"], ondelete="CASCADE")
    op.create_index("uq_idempotency_scope_key", "idempotency_records",
                    ["user_id", "command_type", "idempotency_key"], unique=True)
    op.create_index("ix_idempotency_expires_at", "idempotency_records", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_idempotency_expires_at", table_name="idempotency_records")
    op.drop_index("uq_idempotency_scope_key", table_name="idempotency_records")
    op.drop_constraint("fk_idempotency_records_user_id_users", "idempotency_records", type_="foreignkey")
    for column in ("expires_at", "status", "idempotency_key", "command_type", "user_id"):
        op.drop_column("idempotency_records", column)
