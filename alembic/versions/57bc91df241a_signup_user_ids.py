"""Add a unique, user-selected signup ID for new accounts."""

import sqlalchemy as sa
from alembic import op

revision = "57bc91df241a"
down_revision = "07c9364ea214"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("signup_user_id", sa.String(30), nullable=True))
    op.create_unique_constraint("uq_users_signup_user_id", "users", ["signup_user_id"])


def downgrade():
    op.drop_constraint("uq_users_signup_user_id", "users", type_="unique")
    op.drop_column("users", "signup_user_id")
