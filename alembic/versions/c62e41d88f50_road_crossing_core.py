"""Add Road Crossing round state and shared-wallet ledger types."""
from datetime import datetime

from alembic import op
import sqlalchemy as sa

revision = "c62e41d88f50"
down_revision = "a9c4d21e6b70"
branch_labels = None
depends_on = None

LEDGER_TYPES = (
    "BET_DEBIT", "BET_PAYOUT", "BET_REFUND", "WITHDRAW_RESERVE", "WITHDRAW_RELEASE",
    "CONTEST_ENTRY", "DEPOSIT", "ADMIN_ADJUST", "BONUS_CREDIT", "PROMOTION_CREDIT",
    "GULLAK_DEPOSIT", "GULLAK_RELEASE", "WITHDRAW_FINALIZE", "OPENING_BALANCE",
    "EXCHANGE_ORDER_RESERVE", "EXCHANGE_ORDER_RELEASE", "EXCHANGE_MATCH_REFUND",
    "EXCHANGE_SETTLEMENT_WIN", "EXCHANGE_SETTLEMENT_LOSS", "EXCHANGE_VOID_REFUND",
    "EXCHANGE_COMMISSION", "AVIATOR_BET_DEBIT", "AVIATOR_BET_REFUND", "AVIATOR_BET_PAYOUT",
    "MINI_ROULETTE_RESERVE", "MINI_ROULETTE_SETTLE", "MINI_ROULETTE_RELEASE",
    "FANTASY_PRIZE", "ROAD_RESERVE", "ROAD_SETTLE", "ROAD_RELEASE",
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
    from app.models.road_crossing import RoadAction, RoadResolution, RoadRound, RoadRuleset
    from app.services.road_crossing_rules import RULESET_HASH, RULESET_ID, TERMS

    bind = op.get_bind()
    for model in (RoadRuleset, RoadRound, RoadAction, RoadResolution):
        model.__table__.create(bind, checkfirst=True)
    _replace_ledger_check(LEDGER_TYPES)
    rules = sa.table("road_rulesets",
        sa.column("id", sa.String), sa.column("difficulty", sa.String), sa.column("version", sa.Integer),
        sa.column("terms", sa.JSON), sa.column("rules_hash", sa.String), sa.column("status", sa.String),
        sa.column("created_at", sa.DateTime))
    exists = bind.execute(sa.select(rules.c.id).where(rules.c.id == RULESET_ID)).first()
    if not exists:
        bind.execute(sa.insert(rules).values(id=RULESET_ID, difficulty="easy", version=1, terms=TERMS,
            rules_hash=RULESET_HASH, status="DRAFT", created_at=datetime.utcnow()))


def downgrade():
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT 1 FROM road_rounds LIMIT 1")).first():
        raise RuntimeError("Cannot downgrade while Road Crossing rounds exist")
    if bind.execute(sa.text("SELECT 1 FROM wallet_ledger WHERE entry_type IN ('ROAD_RESERVE','ROAD_SETTLE','ROAD_RELEASE') LIMIT 1")).first():
        raise RuntimeError("Cannot downgrade while Road Crossing wallet entries exist")
    op.drop_table("road_resolutions")
    op.drop_table("road_actions")
    op.drop_table("road_rounds")
    op.drop_table("road_rulesets")
    _replace_ledger_check(LEDGER_TYPES[:-3])
