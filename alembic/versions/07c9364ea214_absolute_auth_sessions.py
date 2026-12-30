"""Preserve the original session start across refresh rotation."""

from alembic import op
import sqlalchemy as sa

revision = "07c9364ea214"
down_revision = "62b911c78ab3"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("refresh_tokens", sa.Column("session_started_at", sa.DateTime()))
    op.execute("""
        UPDATE refresh_tokens AS token SET session_started_at = family.started_at
        FROM (
            SELECT user_id, family_id, MIN(created_at) AS started_at
            FROM refresh_tokens GROUP BY user_id, family_id
        ) AS family
        WHERE token.user_id = family.user_id AND token.family_id = family.family_id
    """)
    # An older API replica can still insert tokens during deployment. The new
    # service uses the oldest start recorded in the family when rotating.
    op.alter_column("refresh_tokens", "session_started_at", nullable=False,
                    server_default=sa.text("(CURRENT_TIMESTAMP AT TIME ZONE 'UTC')"))


def downgrade():
    op.drop_column("refresh_tokens", "session_started_at")
