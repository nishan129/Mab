"""Daily CricketData worker usage by credential fingerprint."""
from alembic import op
import sqlalchemy as sa

revision = "fe87016d9b42"
down_revision = "e1c34fd810b7"
branch_labels = depends_on = None
depends_on = None


def upgrade():
    op.create_table(
        "cricket_key_usage",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("fingerprint", sa.String(64), primary_key=True),
        sa.Column("hits", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("ceiling", sa.Integer(), nullable=False, server_default="100"),
    )


def downgrade():
    op.drop_table("cricket_key_usage")
