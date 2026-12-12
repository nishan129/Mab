"""Release Aviator slots after a bet reaches a terminal state."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d2a7f91c4b60"
down_revision: Union[str, Sequence[str], None] = "c8f24e1d6a90"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("uq_aviator_bet_round_user_panel", "aviator_bets", type_="unique")
    op.create_index("uq_aviator_bet_round_user_panel", "aviator_bets",
        ["round_id", "user_id", "panel"], unique=True,
        postgresql_where=sa.text("status IN ('pending', 'queued', 'active')"),
        sqlite_where=sa.text("status IN ('pending', 'queued', 'active')"))


def downgrade() -> None:
    op.drop_index("uq_aviator_bet_round_user_panel", table_name="aviator_bets")
    op.create_unique_constraint("uq_aviator_bet_round_user_panel", "aviator_bets",
        ["round_id", "user_id", "panel"])
