"""Store the CricketData scoreboard alongside the worker schedule."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "f974c8e1d3b6"
down_revision = "ea71ec9a5d40"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("cricket_provider_sync_state", sa.Column("scoreboard_fixtures", JSONB(), nullable=True))
    op.add_column("cricket_provider_sync_state", sa.Column("scoreboard_synced_at", sa.DateTime(), nullable=True))


def downgrade():
    op.drop_column("cricket_provider_sync_state", "scoreboard_synced_at")
    op.drop_column("cricket_provider_sync_state", "scoreboard_fixtures")
