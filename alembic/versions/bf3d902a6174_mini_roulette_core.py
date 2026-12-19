"""Add isolated Mini Roulette rounds and INR wallet ledger entries."""
from alembic import op
import sqlalchemy as sa

revision = "bf3d902a6174"
down_revision = "a62e7123b9d4"
branch_labels = None
depends_on = None

LEDGER_TYPES = (
    "BET_DEBIT", "BET_PAYOUT", "BET_REFUND", "WITHDRAW_RESERVE", "WITHDRAW_RELEASE",
    "CONTEST_ENTRY", "DEPOSIT", "ADMIN_ADJUST", "BONUS_CREDIT", "PROMOTION_CREDIT",
    "GULLAK_DEPOSIT", "GULLAK_RELEASE", "WITHDRAW_FINALIZE", "OPENING_BALANCE",
    "EXCHANGE_ORDER_RESERVE", "EXCHANGE_ORDER_RELEASE", "EXCHANGE_MATCH_REFUND",
    "EXCHANGE_SETTLEMENT_WIN", "EXCHANGE_SETTLEMENT_LOSS", "EXCHANGE_VOID_REFUND",
    "EXCHANGE_COMMISSION", "AVIATOR_BET_DEBIT", "AVIATOR_BET_REFUND", "AVIATOR_BET_PAYOUT",
    "FANTASY_PRIZE", "MINI_ROULETTE_RESERVE", "MINI_ROULETTE_SETTLE", "MINI_ROULETTE_RELEASE",
)


def _replace_ledger_check(types):
    bind = op.get_bind()
    expression = "entry_type IN (" + ",".join(repr(value) for value in types) + ")"
    if bind.dialect.name == "postgresql":
        op.execute(sa.text(f"ALTER TABLE wallet_ledger ADD CONSTRAINT ck_wallet_ledger_entry_type_new CHECK ({expression}) NOT VALID"))
        op.drop_constraint("ck_wallet_ledger_entry_type", "wallet_ledger", type_="check")
        op.execute(sa.text("ALTER TABLE wallet_ledger RENAME CONSTRAINT ck_wallet_ledger_entry_type_new TO ck_wallet_ledger_entry_type"))
        op.execute(sa.text("ALTER TABLE wallet_ledger VALIDATE CONSTRAINT ck_wallet_ledger_entry_type"))
    else:
        with op.batch_alter_table("wallet_ledger") as batch:
            batch.drop_constraint("ck_wallet_ledger_entry_type", type_="check")
            batch.create_check_constraint("ck_wallet_ledger_entry_type", expression)


def upgrade():
    from app.models.mini_roulette import MiniRouletteBet, MiniRouletteRound, MiniRouletteRoundResolution
    bind = op.get_bind()
    MiniRouletteRound.__table__.create(bind, checkfirst=True)
    MiniRouletteBet.__table__.create(bind, checkfirst=True)
    MiniRouletteRoundResolution.__table__.create(bind, checkfirst=True)
    _replace_ledger_check(LEDGER_TYPES)


def downgrade():
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT 1 FROM wallet_ledger WHERE entry_type IN ('MINI_ROULETTE_RESERVE','MINI_ROULETTE_SETTLE','MINI_ROULETTE_RELEASE') LIMIT 1")).first():
        raise RuntimeError("Cannot downgrade while Mini Roulette wallet ledger entries exist")
    op.drop_table("mini_roulette_round_resolutions")
    op.drop_table("mini_roulette_bets")
    op.drop_table("mini_roulette_rounds")
    _replace_ledger_check(LEDGER_TYPES[:-3])
