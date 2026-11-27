"""Create application tables introduced after the initial schema.

Revision ID: 8a21f4c7d906
Revises: 61f0d3a9b274
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "8a21f4c7d906"
down_revision: Union[str, Sequence[str], None] = "61f0d3a9b274"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "cricket_matches" not in tables:
        op.create_table(
            "cricket_matches",
            sa.Column("id", sa.String(64), nullable=False),
            sa.Column("external_id", sa.String(64)),
            sa.Column("category", sa.String(20), nullable=False),
            sa.Column("tournament", sa.String(150), nullable=False),
            sa.Column("match_type", sa.String(20)),
            sa.Column("stadium", sa.String(150), nullable=False),
            sa.Column("stadium_image", sa.String(255)),
            sa.Column("start_time", sa.String(100), nullable=False),
            sa.Column("scheduled_at", sa.DateTime()),
            sa.Column("status_text", sa.String(100), nullable=False),
            sa.Column("live_summary", sa.String(255)),
            sa.Column("home_code", sa.String(20), nullable=False),
            sa.Column("home_name", sa.String(100), nullable=False),
            sa.Column("home_logo", sa.String(255), nullable=False),
            sa.Column("home_flag", sa.String(10)),
            sa.Column("home_score", sa.String(100)),
            sa.Column("away_code", sa.String(20), nullable=False),
            sa.Column("away_name", sa.String(100), nullable=False),
            sa.Column("away_logo", sa.String(255), nullable=False),
            sa.Column("away_flag", sa.String(10)),
            sa.Column("away_score", sa.String(100)),
            sa.Column("toss_home_odds", sa.Float(), nullable=False),
            sa.Column("toss_away_odds", sa.Float(), nullable=False),
            sa.Column("toss_status", sa.String(20), nullable=False),
            sa.Column("toss_winner", sa.String(20)),
            sa.Column("match_home_odds", sa.Float(), nullable=False),
            sa.Column("match_away_odds", sa.Float(), nullable=False),
            sa.Column("match_status", sa.String(20), nullable=False),
            sa.Column("match_winner", sa.String(20)),
            sa.Column("is_live", sa.Boolean()),
            sa.Column("is_completed", sa.Boolean()),
            sa.Column("created_at", sa.DateTime()),
            sa.Column("updated_at", sa.DateTime()),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_cricket_matches_category", "cricket_matches", ["category"])
        op.create_index("ix_cricket_matches_external_id", "cricket_matches", ["external_id"])

    if "gift_codes" not in tables:
        op.create_table(
            "gift_codes",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("code", sa.String(50), nullable=False),
            sa.Column("reward_amount", sa.Numeric(15, 2), nullable=False),
            sa.Column("max_uses", sa.Integer()), sa.Column("used_count", sa.Integer()),
            sa.Column("is_active", sa.Boolean()), sa.Column("expires_at", sa.DateTime()),
            sa.Column("created_at", sa.DateTime()),
        )
        op.create_index("ix_gift_codes_code", "gift_codes", ["code"], unique=True)

    if "lottery_periods" not in tables:
        op.create_table(
            "lottery_periods",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("game_type", sa.String(50), nullable=False),
            sa.Column("issue_number", sa.String(50), nullable=False),
            sa.Column("result_number", sa.Integer()), sa.Column("result_color", sa.String(50)),
            sa.Column("result_size", sa.String(20)), sa.Column("block_hash", sa.String(100)),
            sa.Column("extra_data", sa.String(255)), sa.Column("status", sa.String(20)),
            sa.Column("start_time", sa.DateTime(), nullable=False),
            sa.Column("end_time", sa.DateTime(), nullable=False), sa.Column("created_at", sa.DateTime()),
        )
        op.create_index("idx_lottery_game_end_time", "lottery_periods", ["game_type", "end_time"])
        op.create_index("idx_lottery_game_status", "lottery_periods", ["game_type", "status"])
        for col in ("end_time", "game_type", "issue_number", "status"):
            op.create_index(f"ix_lottery_periods_{col}", "lottery_periods", [col], unique=col == "issue_number")

    if "revoked_tokens" not in tables:
        op.create_table(
            "revoked_tokens",
            sa.Column("token_hash", sa.String(64), primary_key=True),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("revoked_at", sa.DateTime(), nullable=False),
        )
        op.create_index("idx_revoked_tokens_expiry", "revoked_tokens", ["expires_at"])

    if "sms_otp_challenges" not in tables:
        op.create_table(
            "sms_otp_challenges",
            sa.Column("phone", sa.String(20), primary_key=True),
            sa.Column("code_hash", sa.String(64), nullable=False),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("attempts", sa.Integer(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_sms_otp_challenges_expires_at", "sms_otp_challenges", ["expires_at"])

    if "affiliate_commissions" not in tables:
        op.create_table(
            "affiliate_commissions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("from_user_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("tier", sa.Integer(), nullable=False),
            sa.Column("turnover_amount", sa.Numeric(15, 2), nullable=False),
            sa.Column("commission_rate", sa.Numeric(5, 4), nullable=False),
            sa.Column("commission_amount", sa.Numeric(15, 2), nullable=False),
            sa.Column("status", sa.String(20)), sa.Column("created_at", sa.DateTime()),
            sa.Column("claimed_at", sa.DateTime()),
        )
        for col in ("created_at", "from_user_id", "status", "user_id"):
            op.create_index(f"ix_affiliate_commissions_{col}", "affiliate_commissions", [col])

    if "cricket_bets" not in tables:
        op.create_table(
            "cricket_bets",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("bet_uuid", sa.String(64), nullable=False),
            sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("match_id", sa.String(64), sa.ForeignKey("cricket_matches.id", ondelete="CASCADE"), nullable=False),
            sa.Column("market_type", sa.String(20), nullable=False), sa.Column("selected_team", sa.String(20), nullable=False),
            sa.Column("odds", sa.Float(), nullable=False), sa.Column("bet_amount", sa.Numeric(15, 2), nullable=False),
            sa.Column("win_amount", sa.Numeric(15, 2), nullable=False), sa.Column("multiplier", sa.Float(), nullable=False),
            sa.Column("status", sa.String(20), nullable=False), sa.Column("winning_team", sa.String(20)),
            sa.Column("idempotency_key", sa.String(64)), sa.Column("ip_address", sa.String(45)),
            sa.Column("placed_at", sa.DateTime()), sa.Column("settled_at", sa.DateTime()),
        )
        op.create_index("idx_cricket_bets_match_market", "cricket_bets", ["match_id", "market_type"])
        op.create_index("idx_cricket_bets_user_status", "cricket_bets", ["user_id", "status"])
        op.create_index("ix_cricket_bets_bet_uuid", "cricket_bets", ["bet_uuid"], unique=True)
        op.create_index("ix_cricket_bets_idempotency_key", "cricket_bets", ["idempotency_key"], unique=True)
        for col in ("market_type", "match_id", "placed_at", "status", "user_id"):
            op.create_index(f"ix_cricket_bets_{col}", "cricket_bets", [col])

    if "daily_attendances" not in tables:
        op.create_table(
            "daily_attendances",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("streak_days", sa.Integer(), nullable=False), sa.Column("last_checkin_date", sa.Date()),
            sa.Column("total_claimed_bonus", sa.Numeric(15, 2)), sa.Column("updated_at", sa.DateTime()),
        )
        op.create_index("ix_daily_attendances_user_id", "daily_attendances", ["user_id"], unique=True)

    if "lottery_bets" not in tables:
        op.create_table(
            "lottery_bets",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("period_id", sa.Integer(), sa.ForeignKey("lottery_periods.id", ondelete="CASCADE"), nullable=False),
            sa.Column("game_type", sa.String(50), nullable=False), sa.Column("issue_number", sa.String(50), nullable=False),
            sa.Column("bet_type", sa.String(30), nullable=False), sa.Column("bet_select", sa.String(50), nullable=False),
            sa.Column("bet_amount", sa.Numeric(15, 2), nullable=False), sa.Column("multiple", sa.Integer(), nullable=False),
            sa.Column("fee_amount", sa.Numeric(15, 2)), sa.Column("net_amount", sa.Numeric(15, 2), nullable=False),
            sa.Column("win_amount", sa.Numeric(15, 2)), sa.Column("status", sa.String(20)),
            sa.Column("placed_at", sa.DateTime()), sa.Column("settled_at", sa.DateTime()),
        )
        op.create_index("idx_lottery_bets_user_placed", "lottery_bets", ["user_id", "placed_at"])
        for col in ("game_type", "issue_number", "period_id", "placed_at", "status", "user_id"):
            op.create_index(f"ix_lottery_bets_{col}", "lottery_bets", [col])

    if "user_gift_redemptions" not in tables:
        op.create_table(
            "user_gift_redemptions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("gift_code_id", sa.Integer(), sa.ForeignKey("gift_codes.id", ondelete="CASCADE"), nullable=False),
            sa.Column("code", sa.String(50), nullable=False), sa.Column("amount_rewarded", sa.Numeric(15, 2), nullable=False),
            sa.Column("redeemed_at", sa.DateTime()),
        )
        op.create_index("ix_user_gift_redemptions_user_id", "user_gift_redemptions", ["user_id"])
        op.create_index("uk_user_gift_redemption", "user_gift_redemptions", ["user_id", "gift_code_id"], unique=True)

    columns = {column["name"] for column in inspector.get_columns("users")}
    if "withdraw_pin" not in columns:
        op.add_column("users", sa.Column("withdraw_pin", sa.String(100), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    for name in ("user_gift_redemptions", "lottery_bets", "daily_attendances", "cricket_bets",
                 "affiliate_commissions", "sms_otp_challenges", "revoked_tokens", "lottery_periods", "gift_codes", "cricket_matches"):
        if name in tables:
            op.drop_table(name)
    columns = {column["name"] for column in sa.inspect(bind).get_columns("users")}
    if "withdraw_pin" in columns:
        op.drop_column("users", "withdraw_pin")
