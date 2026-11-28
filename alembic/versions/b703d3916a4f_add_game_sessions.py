"""Add sessions for launched games.

Revision ID: b703d3916a4f
Revises: e5a71c2d9b40
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b703d3916a4f"
down_revision: Union[str, Sequence[str], None] = "e5a71c2d9b40"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "game_sessions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("game_id", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("ended_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["game_id"], ["games.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_game_sessions_game_id", "game_sessions", ["game_id"], unique=False)
    op.create_index("ix_game_sessions_user_id", "game_sessions", ["user_id"], unique=False)
    op.create_index(
        "uq_game_sessions_active",
        "game_sessions",
        ["user_id", "game_id"],
        unique=True,
        sqlite_where=sa.text("status = 'ACTIVE'"),
        postgresql_where=sa.text("status = 'ACTIVE'"),
    )


def downgrade() -> None:
    op.drop_index("uq_game_sessions_active", table_name="game_sessions")
    op.drop_index("ix_game_sessions_user_id", table_name="game_sessions")
    op.drop_index("ix_game_sessions_game_id", table_name="game_sessions")
    op.drop_table("game_sessions")
