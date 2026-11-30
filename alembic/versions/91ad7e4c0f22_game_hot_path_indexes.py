"""Add compound indexes used by settlement and user bet reads."""
from alembic import op

revision = "91ad7e4c0f22"
down_revision = "bca70144c6f1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_lottery_periods_game_status_end", "lottery_periods",
                    ["game_type", "status", "end_time"], unique=False)
    op.create_index("ix_lottery_periods_status_end", "lottery_periods",
                    ["status", "end_time"], unique=False)
    op.create_index("ix_lottery_bets_period_status", "lottery_bets",
                    ["period_id", "status"], unique=False)
    op.create_index("ix_cricket_bets_match_status", "cricket_bets",
                    ["match_id", "status"], unique=False)
    op.create_index("ix_cricket_bets_match_market_status", "cricket_bets",
                    ["match_id", "market_type", "status"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_cricket_bets_match_status", table_name="cricket_bets")
    op.drop_index("ix_cricket_bets_match_market_status", table_name="cricket_bets")
    op.drop_index("ix_lottery_bets_period_status", table_name="lottery_bets")
    op.drop_index("ix_lottery_periods_status_end", table_name="lottery_periods")
    op.drop_index("ix_lottery_periods_game_status_end", table_name="lottery_periods")
