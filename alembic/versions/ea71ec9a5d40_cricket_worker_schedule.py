"""Persist Cricket provider pagination and last fetch error."""

import sqlalchemy as sa
from alembic import op

revision = "ea71ec9a5d40"
down_revision = "57bc91df241a"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("cricket_provider_sync_state", sa.Column("current_offset", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("cricket_provider_sync_state", sa.Column("archive_offset", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("cricket_provider_sync_state", sa.Column("last_error", sa.Text(), nullable=True))


def downgrade():
    op.drop_column("cricket_provider_sync_state", "last_error")
    op.drop_column("cricket_provider_sync_state", "archive_offset")
    op.drop_column("cricket_provider_sync_state", "current_offset")
