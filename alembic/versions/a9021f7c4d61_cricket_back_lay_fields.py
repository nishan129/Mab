"""Add BACK/LAY accounting fields to cricket bets.

Revision ID: a9021f7c4d61
Revises: f8d42a91c6b3
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a9021f7c4d61"
down_revision: Union[str, Sequence[str], None] = "f8d42a91c6b3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("cricket_bets")}
    additions = (
        ("bet_type", sa.String(length=8), "BACK"),
        ("liability", sa.Numeric(15, 2), "0.00"),
        ("potential_profit", sa.Numeric(15, 2), "0.00"),
        ("actual_profit_loss", sa.Numeric(15, 2), None),
    )
    for name, type_, default in additions:
        if name not in columns:
            kwargs = {"nullable": name == "actual_profit_loss"}
            if default is not None:
                kwargs["server_default"] = default
            op.add_column("cricket_bets", sa.Column(name, type_, **kwargs))


def downgrade() -> None:
    for name in ("actual_profit_loss", "potential_profit", "liability", "bet_type"):
        op.drop_column("cricket_bets", name)
