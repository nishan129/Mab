"""Track Aviator Redis registration outcomes for main-wallet bets."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b21e8a7f4c30"
down_revision: Union[str, Sequence[str], None] = "a9c31e7d52f0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("aviator_bets", sa.Column("redis_registration_state", sa.String(12),
        nullable=False, server_default="registered"))
    check = "redis_registration_state IN ('pending', 'registered', 'rejected', 'unknown')"
    if op.get_bind().dialect.name == "postgresql":
        op.execute(sa.text("ALTER TABLE aviator_bets ADD CONSTRAINT "
            "ck_aviator_bet_redis_registration_state CHECK (" + check + ") NOT VALID"))
        op.execute(sa.text("ALTER TABLE aviator_bets VALIDATE CONSTRAINT "
            "ck_aviator_bet_redis_registration_state"))
    else:
        with op.batch_alter_table("aviator_bets") as batch:
            batch.create_check_constraint("ck_aviator_bet_redis_registration_state", check)


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.drop_constraint("ck_aviator_bet_redis_registration_state", "aviator_bets", type_="check")
        op.drop_column("aviator_bets", "redis_registration_state")
    else:
        with op.batch_alter_table("aviator_bets") as batch:
            batch.drop_constraint("ck_aviator_bet_redis_registration_state", type_="check")
            batch.drop_column("redis_registration_state")
