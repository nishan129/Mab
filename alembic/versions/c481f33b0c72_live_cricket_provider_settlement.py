"""Make cricket markets provider-backed and settlements auditable.

Revision ID: c481f33b0c72
Revises: d91c2a8ef470
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c481f33b0c72"
down_revision: Union[str, Sequence[str], None] = "d91c2a8ef470"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    match_cols = {col["name"]: col for col in inspector.get_columns("cricket_matches")}
    bet_cols = {col["name"] for col in inspector.get_columns("cricket_bets")}
    indexes = {idx["name"]: idx for idx in inspector.get_indexes("cricket_bets")}
    constraints = {item["name"] for item in inspector.get_unique_constraints("cricket_bets")}

    for name in ("toss_home_odds", "toss_away_odds", "match_home_odds", "match_away_odds"):
        col = match_cols.get(name)
        if col and not col["nullable"]:
            op.alter_column("cricket_matches", name, existing_type=sa.Float(), nullable=True, server_default=None)
        elif col:
            op.alter_column("cricket_matches", name, existing_type=sa.Float(), server_default=None)

    # Remove legacy placeholder prices from stored matches as well as the schema defaults.
    op.execute(sa.text("UPDATE cricket_matches SET toss_home_odds = NULL, toss_away_odds = NULL, match_home_odds = NULL, match_away_odds = NULL"))
    op.execute(sa.text("UPDATE cricket_matches SET toss_status = CASE WHEN toss_winner IS NULL THEN 'SUSPENDED' ELSE 'SETTLED' END, match_status = CASE WHEN match_winner IS NULL THEN 'SUSPENDED' ELSE 'SETTLED' END"))

    if "master_bet_id" not in bet_cols:
        op.add_column("cricket_bets", sa.Column("master_bet_id", sa.Integer(), nullable=True))
        op.create_foreign_key("fk_cricket_bets_master_bet_id_bets", "cricket_bets", "bets", ["master_bet_id"], ["id"], ondelete="SET NULL")
        op.create_unique_constraint("uq_cricket_bets_master_bet_id", "cricket_bets", ["master_bet_id"])
    if "cash_stake" not in bet_cols:
        op.add_column("cricket_bets", sa.Column("cash_stake", sa.Numeric(15, 2), nullable=False, server_default="0.00"))
    if "bonus_stake" not in bet_cols:
        op.add_column("cricket_bets", sa.Column("bonus_stake", sa.Numeric(15, 2), nullable=False, server_default="0.00"))
    if "refund_amount" not in bet_cols:
        op.add_column("cricket_bets", sa.Column("refund_amount", sa.Numeric(15, 2), nullable=False, server_default="0.00"))
    if "idempotency_key" in bet_cols:
        op.alter_column("cricket_bets", "idempotency_key", existing_type=sa.String(length=64), type_=sa.String(length=128), nullable=True)

    for index_name, index in indexes.items():
        if index_name == "ix_cricket_bets_idempotency_key" and index.get("unique"):
            op.drop_index(index_name, table_name="cricket_bets")
    if "uq_cricket_bet_user_idempotency" not in constraints:
        op.create_unique_constraint("uq_cricket_bet_user_idempotency", "cricket_bets", ["user_id", "idempotency_key"])


def downgrade() -> None:
    op.drop_constraint("uq_cricket_bet_user_idempotency", "cricket_bets", type_="unique")
    op.create_index("ix_cricket_bets_idempotency_key", "cricket_bets", ["idempotency_key"], unique=True)
    op.drop_constraint("uq_cricket_bets_master_bet_id", "cricket_bets", type_="unique")
    op.drop_constraint("fk_cricket_bets_master_bet_id_bets", "cricket_bets", type_="foreignkey")
    op.drop_column("cricket_bets", "refund_amount")
    op.drop_column("cricket_bets", "bonus_stake")
    op.drop_column("cricket_bets", "cash_stake")
    op.drop_column("cricket_bets", "master_bet_id")
    for name, default in (("toss_home_odds", "1.95"), ("toss_away_odds", "1.95"), ("match_home_odds", "1.85"), ("match_away_odds", "1.95")):
        op.execute(sa.text(f"UPDATE cricket_matches SET {name} = {default} WHERE {name} IS NULL"))
        op.alter_column("cricket_matches", name, existing_type=sa.Float(), nullable=False, server_default=default)
