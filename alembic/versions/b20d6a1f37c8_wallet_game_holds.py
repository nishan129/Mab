"""Separate game holds from withdrawal frozen funds."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b20d6a1f37c8"
down_revision: Union[str, Sequence[str], None] = "a17c4e9b20d1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("wallets", sa.Column("frozen_game", sa.Numeric(18, 2), nullable=False, server_default="0.00"))
    op.alter_column("wallets", "frozen_game", server_default=None)


def downgrade() -> None:
    op.drop_column("wallets", "frozen_game")
