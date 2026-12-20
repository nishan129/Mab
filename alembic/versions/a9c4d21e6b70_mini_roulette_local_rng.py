"""Persist encrypted Mini Roulette server seeds in the existing main database."""
from alembic import op
import sqlalchemy as sa

revision = "a9c4d21e6b70"
down_revision = "bf3d902a6174"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("mini_roulette_rounds")}
    if "encrypted_server_seed" not in columns:
        op.add_column("mini_roulette_rounds", sa.Column("encrypted_server_seed", sa.LargeBinary(), nullable=True))
    if "server_seed_iv" not in columns:
        op.add_column("mini_roulette_rounds", sa.Column("server_seed_iv", sa.LargeBinary(), nullable=True))
    indexes = {index["name"] for index in sa.inspect(bind).get_indexes("mini_roulette_rounds")}
    if "ix_mr_rounds_accepted" not in indexes:
        op.create_index("ix_mr_rounds_accepted", "mini_roulette_rounds", ["status", "accepted_at", "id"])
    # Old service-backed commitments cannot be finalized by the local RNG. Close
    # unused commitments and route any accepted hold to the existing review/refund flow.
    op.execute(sa.text(
        "UPDATE mini_roulette_rounds SET status='EXPIRED' WHERE status='COMMITTED'"
    ))
    op.execute(sa.text(
        "UPDATE mini_roulette_rounds SET status='REVIEW_REQUIRED' WHERE status='ACCEPTED'"
    ))


def downgrade():
    bind = op.get_bind()
    active_seed = bind.execute(sa.text(
        "SELECT 1 FROM mini_roulette_rounds "
        "WHERE status IN ('COMMITTED','ACCEPTED','REVIEW_REQUIRED') "
        "AND encrypted_server_seed IS NOT NULL LIMIT 1"
    )).first()
    if active_seed:
        raise RuntimeError("Cannot remove local RNG seed storage while an unresolved round still depends on it")
    indexes = {index["name"] for index in sa.inspect(bind).get_indexes("mini_roulette_rounds")}
    if "ix_mr_rounds_accepted" in indexes:
        op.drop_index("ix_mr_rounds_accepted", table_name="mini_roulette_rounds")
    columns = {column["name"] for column in sa.inspect(bind).get_columns("mini_roulette_rounds")}
    if "server_seed_iv" in columns:
        op.drop_column("mini_roulette_rounds", "server_seed_iv")
    if "encrypted_server_seed" in columns:
        op.drop_column("mini_roulette_rounds", "encrypted_server_seed")
