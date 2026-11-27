"""Add admin wallet adjustment ledger.

Revision ID: 0a4b9c7d31ef
Revises: c481f33b0c72
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0a4b9c7d31ef"
down_revision: Union[str, Sequence[str], None] = "c481f33b0c72"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    payment_columns = {column["name"] for column in sa.inspect(bind).get_columns("payment_orders")}
    if "review_remark" not in payment_columns:
        op.add_column("payment_orders", sa.Column("review_remark", sa.String(500), nullable=True))
    if "wallet_transactions" not in sa.inspect(bind).get_table_names():
        op.create_table(
            "wallet_transactions",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("request_key", sa.String(64), nullable=True, unique=True),
            sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
            sa.Column("admin_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
            sa.Column("amount", sa.Numeric(15, 2), nullable=False),
            sa.Column("balance_after", sa.Numeric(15, 2), nullable=False),
            sa.Column("transaction_type", sa.String(40), nullable=False),
            sa.Column("reason", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_wallet_transactions_user_id", "wallet_transactions", ["user_id"])
        op.create_index("ix_wallet_transactions_admin_id", "wallet_transactions", ["admin_id"])
        op.create_index("ix_wallet_transactions_created_at", "wallet_transactions", ["created_at"])
        op.create_index("ix_wallet_transactions_request_key", "wallet_transactions", ["request_key"])


def downgrade() -> None:
    payment_columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("payment_orders")}
    if "review_remark" in payment_columns:
        op.drop_column("payment_orders", "review_remark")
    if "wallet_transactions" in sa.inspect(op.get_bind()).get_table_names():
        op.drop_table("wallet_transactions")
