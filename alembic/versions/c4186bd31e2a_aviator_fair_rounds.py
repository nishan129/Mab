"""Add provably fair Aviator rounds, queued bets, and auto-bet controls."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "c4186bd31e2a"
down_revision: Union[str, Sequence[str], None] = "a73d2f9c4b10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("aviator_rounds", "crash", new_column_name="crash_multiplier")
    op.alter_column("aviator_rounds", "crash_multiplier", type_=sa.Numeric(18, 2),
                    existing_type=sa.Numeric(10, 2))
    op.alter_column("aviator_game_state", "crash", type_=sa.Numeric(18, 2),
                    existing_type=sa.Numeric(10, 2))
    op.add_column("aviator_rounds", sa.Column("server_seed_hash", sa.String(64), nullable=True))
    op.add_column("aviator_rounds", sa.Column("server_seed", sa.String(64), nullable=True))
    op.add_column("aviator_rounds", sa.Column("client_seed", sa.String(128), nullable=True))
    op.add_column("aviator_rounds", sa.Column("nonce", sa.BigInteger(), nullable=True))
    op.add_column("aviator_rounds", sa.Column("state", sa.String(12), nullable=True))
    op.add_column("aviator_rounds", sa.Column("started_at", sa.DateTime(), nullable=True))
    op.add_column("aviator_rounds", sa.Column("crashed_at", sa.DateTime(), nullable=True))
    op.execute("UPDATE aviator_rounds SET state='CRASHED', started_at=created_at, crashed_at=created_at WHERE state IS NULL")
    op.alter_column("aviator_rounds", "state", nullable=False, server_default="CRASHED")
    op.create_check_constraint("ck_aviator_round_state", "aviator_rounds",
                               "state IN ('WAITING', 'FLYING', 'CRASHED', 'VOID')")

    op.add_column("aviator_game_state", sa.Column("bot_bets", postgresql.JSONB(astext_type=sa.Text()),
                                                   nullable=False, server_default=sa.text("'[]'::jsonb")))
    op.drop_constraint("ck_aviator_game_state_phase", "aviator_game_state", type_="check")
    op.execute("UPDATE aviator_game_state SET phase='WAITING' WHERE phase='BETTING'")
    op.execute("UPDATE aviator_game_state SET phase='FLYING' WHERE phase='RUNNING'")
    op.create_check_constraint("ck_aviator_game_state_phase", "aviator_game_state",
                               "phase IN ('WAITING', 'FLYING', 'CRASHED')")

    op.drop_constraint("ck_aviator_bet_status", "aviator_bets", type_="check")
    op.execute("UPDATE aviator_bets SET status='pending' WHERE status='placed'")
    op.add_column("aviator_bets", sa.Column("auto_bet", sa.Boolean(), nullable=False,
                                             server_default=sa.false()))
    op.create_check_constraint("ck_aviator_bet_status", "aviator_bets",
                               "status IN ('pending', 'active', 'won', 'lost', 'cancelled')")
    op.alter_column("aviator_bets", "status", server_default="pending")

    op.create_table(
        "aviator_auto_bet_settings",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("panel", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("auto_cashout", sa.Numeric(10, 2), nullable=True),
        sa.Column("stop_on_win", sa.Numeric(18, 2), nullable=True),
        sa.Column("stop_on_loss", sa.Numeric(18, 2), nullable=True),
        sa.Column("rounds_remaining", sa.Integer(), nullable=True),
        sa.Column("realized_net", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("panel IN (1, 2)", name="ck_aviator_auto_bet_panel"),
        sa.CheckConstraint("amount >= 1 AND amount <= 5000", name="ck_aviator_auto_bet_amount"),
        sa.CheckConstraint("rounds_remaining IS NULL OR rounds_remaining >= 0", name="ck_aviator_auto_bet_rounds"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "panel", name="uq_aviator_auto_bet_user_panel"),
    )
    op.create_index("ix_aviator_auto_bet_settings_user_id", "aviator_auto_bet_settings", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_aviator_auto_bet_settings_user_id", table_name="aviator_auto_bet_settings")
    op.drop_table("aviator_auto_bet_settings")
    op.drop_constraint("ck_aviator_bet_status", "aviator_bets", type_="check")
    op.execute("UPDATE aviator_bets SET status='placed' WHERE status IN ('pending', 'active')")
    op.create_check_constraint("ck_aviator_bet_status", "aviator_bets",
                               "status IN ('placed', 'won', 'lost', 'cancelled')")
    op.alter_column("aviator_bets", "status", server_default="placed")
    op.drop_column("aviator_bets", "auto_bet")
    op.drop_constraint("ck_aviator_game_state_phase", "aviator_game_state", type_="check")
    op.execute("UPDATE aviator_game_state SET phase='RUNNING' WHERE phase='FLYING'")
    op.create_check_constraint("ck_aviator_game_state_phase", "aviator_game_state",
                               "phase IN ('WAITING', 'BETTING', 'RUNNING', 'CRASHED')")
    op.drop_column("aviator_game_state", "bot_bets")
    op.drop_constraint("ck_aviator_round_state", "aviator_rounds", type_="check")
    op.drop_column("aviator_rounds", "crashed_at")
    op.drop_column("aviator_rounds", "started_at")
    op.drop_column("aviator_rounds", "state")
    op.drop_column("aviator_rounds", "nonce")
    op.drop_column("aviator_rounds", "client_seed")
    op.drop_column("aviator_rounds", "server_seed")
    op.drop_column("aviator_rounds", "server_seed_hash")
    op.alter_column("aviator_rounds", "crash_multiplier", new_column_name="crash")
    op.alter_column("aviator_rounds", "crash", type_=sa.Numeric(10, 2),
                    existing_type=sa.Numeric(18, 2))
    op.alter_column("aviator_game_state", "crash", type_=sa.Numeric(10, 2),
                    existing_type=sa.Numeric(18, 2))
