"""Share CricketData discovery, quota cooldown and confirmed omissions across workers."""
from alembic import op
import sqlalchemy as sa


revision = "d943b2a801fc"
down_revision = "c31e7b2a48d9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("cricket_matches", sa.Column("feed_misses", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("cricket_provider_sync_state", sa.Column("last_discovery_at", sa.DateTime()))
    op.add_column("cricket_provider_sync_state", sa.Column("next_sync_at", sa.DateTime()))
    op.add_column("cricket_provider_sync_state", sa.Column("hits_today", sa.Integer()))
    op.add_column("cricket_provider_sync_state", sa.Column("hits_limit", sa.Integer()))


def downgrade() -> None:
    for name in ("hits_limit", "hits_today", "next_sync_at", "last_discovery_at"):
        op.drop_column("cricket_provider_sync_state", name)
    op.drop_column("cricket_matches", "feed_misses")
