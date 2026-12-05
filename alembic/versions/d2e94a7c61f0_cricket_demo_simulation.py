"""Persist the isolated cricket demo simulation state."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d2e94a7c61f0"
down_revision: Union[str, Sequence[str], None] = "c8ad3142a65c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "cricket_demo_match_state",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("cricket_demo_match_state")
