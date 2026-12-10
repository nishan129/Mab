"""Queue states, hot-path indexes, and durable Aviator action idempotency."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "d73a20b49f61"
down_revision: Union[str, Sequence[str], None] = "c4186bd31e2a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_aviator_bet_status", "aviator_bets", type_="check")
    op.create_check_constraint("ck_aviator_bet_status", "aviator_bets",
        "status IN ('pending', 'queued', 'active', 'won', 'lost', 'cancelled')")

    inspector = sa.inspect(op.get_bind())
    existing = {index["name"] for index in inspector.get_indexes("aviator_bets")}
    for name, columns in (
        ("ix_aviator_bets_user_round", ["user_id", "round_id"]),
        ("ix_aviator_bets_status", ["status"]),
        ("ix_aviator_bets_round_status", ["round_id", "status"]),
    ):
        if name not in existing:
            op.create_index(name, "aviator_bets", columns)

    op.create_table(
        "aviator_actions",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=80), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=12), nullable=False),
        sa.Column("round_id", sa.Integer(), nullable=False),
        sa.Column("panel", sa.SmallInteger(), nullable=False),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "idempotency_key", name="uq_aviator_action_user_key"),
    )
    op.create_index("ix_aviator_actions_created_at", "aviator_actions", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_aviator_actions_created_at", table_name="aviator_actions")
    op.drop_table("aviator_actions")
    op.drop_index("ix_aviator_bets_round_status", table_name="aviator_bets")
    op.drop_index("ix_aviator_bets_status", table_name="aviator_bets")
    op.drop_index("ix_aviator_bets_user_round", table_name="aviator_bets")
    op.execute("UPDATE aviator_bets SET status = 'pending' WHERE status = 'queued'")
    op.drop_constraint("ck_aviator_bet_status", "aviator_bets", type_="check")
    op.create_check_constraint("ck_aviator_bet_status", "aviator_bets",
        "status IN ('pending', 'active', 'won', 'lost', 'cancelled')")
