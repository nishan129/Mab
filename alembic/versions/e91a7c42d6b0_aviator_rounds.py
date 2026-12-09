"""Persist authoritative Aviator round results without a demo wallet."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "e91a7c42d6b0"
down_revision: Union[str, Sequence[str], None] = "d4e25f81c903"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "aviator_rounds",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("crash", sa.Numeric(10, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("aviator_rounds")
