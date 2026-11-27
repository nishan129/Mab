"""Add live lottery commitment and wager idempotency fields.

Revision ID: d91c2a8ef470
Revises: 8a21f4c7d906
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d91c2a8ef470"
down_revision: Union[str, Sequence[str], None] = "8a21f4c7d906"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    period_cols = {col["name"] for col in inspector.get_columns("lottery_periods")}
    bet_cols = {col["name"] for col in inspector.get_columns("lottery_bets")}
    indexes = {idx["name"]: idx for idx in inspector.get_indexes("lottery_periods")}
    if indexes.get("ix_lottery_periods_issue_number", {}).get("unique"):
        op.drop_index("ix_lottery_periods_issue_number", table_name="lottery_periods")
    if "seed_commitment" not in period_cols:
        op.add_column("lottery_periods", sa.Column("seed_commitment", sa.String(64), nullable=True))
    if "server_seed" not in period_cols:
        op.add_column("lottery_periods", sa.Column("server_seed", sa.String(64), nullable=True))
    constraints = {c["name"] for c in inspector.get_unique_constraints("lottery_periods")}
    indexes = {idx["name"] for idx in sa.inspect(bind).get_indexes("lottery_periods")}
    if "uq_lottery_game_issue" not in constraints and "uq_lottery_game_issue" not in indexes:
        op.create_unique_constraint("uq_lottery_game_issue", "lottery_periods", ["game_type", "issue_number"])
    if "idempotency_key" not in bet_cols:
        op.add_column("lottery_bets", sa.Column("idempotency_key", sa.String(128), nullable=True))
    if "request_hash" not in bet_cols:
        op.add_column("lottery_bets", sa.Column("request_hash", sa.String(64), nullable=True))
    constraints = {c["name"] for c in sa.inspect(bind).get_unique_constraints("lottery_bets")}
    indexes = {idx["name"] for idx in sa.inspect(bind).get_indexes("lottery_bets")}
    if "uq_lottery_bet_user_idempotency" not in constraints and "uq_lottery_bet_user_idempotency" not in indexes:
        op.create_unique_constraint("uq_lottery_bet_user_idempotency", "lottery_bets", ["user_id", "idempotency_key"])


def downgrade() -> None:
    op.drop_constraint("uq_lottery_bet_user_idempotency", "lottery_bets", type_="unique")
    op.drop_column("lottery_bets", "request_hash")
    op.drop_column("lottery_bets", "idempotency_key")
    op.drop_constraint("uq_lottery_game_issue", "lottery_periods", type_="unique")
    op.drop_column("lottery_periods", "server_seed")
    op.drop_column("lottery_periods", "seed_commitment")
