"""Retire CricketData key pooling while preserving historical usage."""
from alembic import op

revision = "a62e7123b9d4"
down_revision = "fe87016d9b42"
branch_labels = None
depends_on = None


def upgrade():
    op.rename_table("cricket_key_usage", "cricket_key_usage_archive")


def downgrade():
    op.rename_table("cricket_key_usage_archive", "cricket_key_usage")
