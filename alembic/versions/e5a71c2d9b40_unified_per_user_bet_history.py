"""Add durable game metadata for the unified bet history ledger.

Revision ID: e5a71c2d9b40
Revises: a9021f7c4d61
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e5a71c2d9b40"
down_revision: Union[str, Sequence[str], None] = "a9021f7c4d61"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "bets" not in tables:
        return

    columns = {column["name"] for column in inspector.get_columns("bets")}
    additions = (
        ("game_type", sa.String(50)),
        ("round_number", sa.String(100)),
        ("selected_option", sa.String(150)),
        ("result", sa.String(255)),
        ("actual_profit_loss", sa.Numeric(15, 2)),
        ("idempotency_key", sa.String(128)),
    )
    for name, column_type in additions:
        if name not in columns:
            op.add_column("bets", sa.Column(name, column_type, nullable=True))

    existing_indexes = {index["name"] for index in sa.inspect(bind).get_indexes("bets")}
    for name, fields in (
        ("ix_bets_game_type", ["game_type"]),
        ("ix_bets_round_number", ["round_number"]),
        ("idx_bets_user_status_placed", ["user_id", "status", "placed_at"]),
    ):
        if name not in existing_indexes:
            op.create_index(name, "bets", fields, unique=False)

    constraints = {item["name"] for item in sa.inspect(bind).get_unique_constraints("bets")}
    if "uq_bets_user_idempotency" not in constraints:
        op.create_unique_constraint("uq_bets_user_idempotency", "bets", ["user_id", "idempotency_key"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "bets" not in set(inspector.get_table_names()):
        return
    constraints = {item["name"] for item in inspector.get_unique_constraints("bets")}
    if "uq_bets_user_idempotency" in constraints:
        op.drop_constraint("uq_bets_user_idempotency", "bets", type_="unique")
    indexes = {item["name"] for item in sa.inspect(bind).get_indexes("bets")}
    for name in ("ix_bets_game_type", "ix_bets_round_number", "idx_bets_user_status_placed"):
        if name in indexes:
            op.drop_index(name, table_name="bets")
    columns = {column["name"] for column in sa.inspect(bind).get_columns("bets")}
    for name in ("idempotency_key", "actual_profit_loss", "result", "selected_option", "round_number", "game_type"):
        if name in columns:
            op.drop_column("bets", name)
