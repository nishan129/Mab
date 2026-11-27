"""Add provider eligibility and persistent CricketData fantasy snapshots."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f8d42a91c6b3"
down_revision: Union[str, Sequence[str], None] = "c472d05b1e39"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    columns = {column["name"] for column in inspector.get_columns("cricket_matches")}
    if "fantasy_enabled" not in columns:
        op.add_column("cricket_matches", sa.Column("fantasy_enabled", sa.Boolean(), nullable=False, server_default=sa.false()))
        op.alter_column("cricket_matches", "fantasy_enabled", server_default=None)

    if "cricket_fantasy_snapshots" not in inspector.get_table_names():
        op.create_table(
            "cricket_fantasy_snapshots",
            sa.Column("match_id", sa.String(64), sa.ForeignKey("cricket_matches.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("squad_data", sa.Text(), nullable=True),
            sa.Column("scorecard_data", sa.Text(), nullable=True),
            sa.Column("points_data", sa.Text(), nullable=True),
            sa.Column("last_errors", sa.Text(), nullable=True),
            sa.Column("squad_synced_at", sa.DateTime(), nullable=True),
            sa.Column("scorecard_synced_at", sa.DateTime(), nullable=True),
            sa.Column("points_synced_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )

    if "cricket_provider_sync_state" not in inspector.get_table_names():
        op.create_table(
            "cricket_provider_sync_state",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("last_sync_at", sa.DateTime(), nullable=True),
        )


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "cricket_fantasy_snapshots" in inspector.get_table_names():
        op.drop_table("cricket_fantasy_snapshots")
    if "cricket_provider_sync_state" in inspector.get_table_names():
        op.drop_table("cricket_provider_sync_state")
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("cricket_matches")}
    if "fantasy_enabled" in columns:
        op.drop_column("cricket_matches", "fantasy_enabled")
