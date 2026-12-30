"""Replace legacy OTP storage and enforce daily reward entitlements."""

from alembic import op
import sqlalchemy as sa


revision = "318aed920fb5"
down_revision = "f41d9c62b803"
branch_labels = None
depends_on = None


def upgrade():
    # Legacy challenges used a fixed code. None are carried forward.
    op.drop_table("sms_otp_challenges")
    op.create_table(
        "sms_verification_challenges",
        sa.Column("phone", sa.String(20), primary_key=True),
        sa.Column("scope", sa.String(32), primary_key=True),
        sa.Column("generation", sa.String(32), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_sms_verification_challenges_expires_at", "sms_verification_challenges", ["expires_at"])
    op.create_table(
        "sms_rate_buckets",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "daily_reward_claims",
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("reward", sa.String(32), primary_key=True),
        sa.Column("claim_day", sa.Date(), primary_key=True),
    )


def downgrade():
    op.drop_table("daily_reward_claims")
    op.drop_table("sms_rate_buckets")
    op.drop_table("sms_verification_challenges")
    op.create_table(
        "sms_otp_challenges",
        sa.Column("phone", sa.String(20), primary_key=True),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_sms_otp_challenges_expires_at", "sms_otp_challenges", ["expires_at"])
