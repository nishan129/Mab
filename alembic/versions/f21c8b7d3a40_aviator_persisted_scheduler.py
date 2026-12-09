"""Persist current Aviator scheduler phase for restart-safe rounds."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "f21c8b7d3a40"
down_revision: Union[str, Sequence[str], None] = "e91a7c42d6b0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "aviator_game_state",
        sa.Column("id", sa.SmallInteger(), nullable=False),
        sa.Column("round_id", sa.Integer(), nullable=False),
        sa.Column("phase", sa.String(length=12), nullable=False),
        sa.Column("crash", sa.Numeric(10, 2), nullable=False),
        sa.Column("phase_started_at", sa.DateTime(), nullable=False),
        sa.Column("phase_ends_at", sa.DateTime(), nullable=False),
        sa.Column("flight_started_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("id = 1", name="ck_aviator_game_state_singleton"),
        sa.CheckConstraint("phase IN ('WAITING', 'BETTING', 'RUNNING', 'CRASHED')", name="ck_aviator_game_state_phase"),
    )


def downgrade() -> None:
    op.drop_table("aviator_game_state")
