"""Allow withdrawals from eligible cash and bonus balances.

Revision ID: c472d05b1e39
Revises: f731d0c9a2b1
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "c472d05b1e39"
down_revision: Union[str, Sequence[str], None] = "f731d0c9a2b1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("withdrawal_orders")}
    if "cash_reserved_amount" not in columns:
        op.add_column("withdrawal_orders", sa.Column("cash_reserved_amount", sa.Numeric(15, 2), nullable=True))
    if "bonus_reserved_amount" not in columns:
        op.add_column("withdrawal_orders", sa.Column("bonus_reserved_amount", sa.Numeric(15, 2), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("withdrawal_orders")}
    for name in ("bonus_reserved_amount", "cash_reserved_amount"):
        if name in columns:
            op.drop_column("withdrawal_orders", name)
