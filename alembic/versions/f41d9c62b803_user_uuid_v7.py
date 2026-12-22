"""Add and backfill UUID v7 user identifiers without changing primary keys."""
from alembic import op
import sqlalchemy as sa

from app.core.user_ids import new_user_id

revision = "f41d9c62b803"
down_revision = "c62e41d88f50"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=True))
    bind = op.get_bind()
    users = sa.table("users", sa.column("id", sa.Integer), sa.column("user_id", sa.Uuid(as_uuid=True)))
    while True:
        ids = bind.execute(sa.select(users.c.id).where(users.c.user_id.is_(None))
                           .order_by(users.c.id).limit(1000)).scalars().all()
        if not ids:
            break
        bind.execute(
            users.update().where(users.c.id == sa.bindparam("existing_id"))
            .values(user_id=sa.bindparam("new_id")),
            [{"existing_id": existing_id, "new_id": new_user_id()} for existing_id in ids],
        )
    # Keep inserts from existing application instances working during deployment.
    # PostgreSQL supplies a UUID v7 even when an older caller omits the column.
    default = sa.text(
        "(lpad(to_hex(floor(extract(epoch from clock_timestamp()) * 1000)::bigint), 12, '0')"
        " || '7' || substr(replace(gen_random_uuid()::text, '-', ''), 14, 3)"
        " || substr(replace(gen_random_uuid()::text, '-', ''), 17))::uuid"
    )
    op.alter_column("users", "user_id", nullable=False, server_default=default)
    op.create_unique_constraint("uq_users_user_id", "users", ["user_id"])


def downgrade():
    op.drop_constraint("uq_users_user_id", "users", type_="unique")
    op.drop_column("users", "user_id")
