import importlib.util
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations


MIGRATION_PATH = (Path(__file__).parents[2] / "alembic" / "versions" /
    "a9c31e7d52f0_aviator_main_wallet_prerequisites.py")
SPEC = importlib.util.spec_from_file_location("aviator_main_wallet_migration", MIGRATION_PATH)
MIGRATION = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MIGRATION)
REGISTRATION_MIGRATION_PATH = (Path(__file__).parents[2] / "alembic" / "versions" /
    "b21e8a7f4c30_aviator_redis_registration_state.py")
REGISTRATION_SPEC = importlib.util.spec_from_file_location(
    "aviator_redis_registration_migration", REGISTRATION_MIGRATION_PATH)
REGISTRATION_MIGRATION = importlib.util.module_from_spec(REGISTRATION_SPEC)
REGISTRATION_SPEC.loader.exec_module(REGISTRATION_MIGRATION)


def _database():
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(sa.text("CREATE TABLE users (id INTEGER PRIMARY KEY)"))
        conn.execute(sa.text("""
            CREATE TABLE wallet_ledger (
                id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, wallet_id INTEGER NOT NULL,
                transaction_id VARCHAR(100) NOT NULL, field VARCHAR(40) NOT NULL,
                entry_type VARCHAR(40) NOT NULL, amount NUMERIC(18,2) NOT NULL,
                balance_before NUMERIC(18,2) NOT NULL, balance_after NUMERIC(18,2) NOT NULL,
                reference_type VARCHAR(50), reference_id VARCHAR(100), idempotency_key VARCHAR(160),
                CONSTRAINT ck_wallet_ledger_entry_type CHECK (entry_type IN
                    ('BET_DEBIT','BET_PAYOUT','BET_REFUND','WITHDRAW_RESERVE','WITHDRAW_RELEASE',
                     'CONTEST_ENTRY','DEPOSIT','ADMIN_ADJUST','BONUS_CREDIT','PROMOTION_CREDIT',
                     'GULLAK_DEPOSIT','GULLAK_RELEASE','WITHDRAW_FINALIZE','OPENING_BALANCE',
                     'EXCHANGE_ORDER_RESERVE','EXCHANGE_ORDER_RELEASE','EXCHANGE_MATCH_REFUND',
                     'EXCHANGE_SETTLEMENT_WIN','EXCHANGE_SETTLEMENT_LOSS','EXCHANGE_VOID_REFUND',
                     'EXCHANGE_COMMISSION'))
            )
        """))
        conn.execute(sa.text("""
            CREATE TABLE aviator_bets (
                id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, round_id INTEGER NOT NULL,
                panel INTEGER NOT NULL, amount NUMERIC(18,2) NOT NULL, status VARCHAR(12) NOT NULL
            )
        """))
    return engine


def _run(engine, operation):
    with engine.begin() as conn:
        ctx = MigrationContext.configure(conn)
        with Operations.context(ctx):
            operation()


def test_migration_upgrade_and_downgrade_on_disposable_sqlite():
    engine = _database()
    _run(engine, MIGRATION.upgrade)
    _run(engine, REGISTRATION_MIGRATION.upgrade)
    inspector = sa.inspect(engine)
    assert "wallet_mode" in {col["name"] for col in inspector.get_columns("aviator_bets")}
    assert "redis_registration_state" in {col["name"] for col in inspector.get_columns("aviator_bets")}
    with engine.connect() as conn:
        conn.execute(sa.text("INSERT INTO aviator_bets (id,user_id,round_id,panel,amount,status) "
            "VALUES (1,1,1,1,1,'pending')"))
        assert conn.execute(sa.text("SELECT wallet_mode FROM aviator_bets WHERE id=1")).scalar_one() == "legacy"
        assert conn.execute(sa.text("SELECT redis_registration_state FROM aviator_bets WHERE id=1")).scalar_one() == "registered"
    assert "uq_wallet_ledger_reference_entry_kind" in {
        ix["name"] for ix in inspector.get_indexes("wallet_ledger")}
    _run(engine, REGISTRATION_MIGRATION.downgrade)
    _run(engine, MIGRATION.downgrade)
    assert "wallet_mode" not in {col["name"] for col in sa.inspect(engine).get_columns("aviator_bets")}


def test_migration_duplicate_guard_fails_before_adding_unique_index():
    engine = _database()
    with engine.begin() as conn:
        for ident in (1, 2):
            conn.execute(sa.text("""
                INSERT INTO wallet_ledger (id,user_id,wallet_id,transaction_id,field,entry_type,
                    amount,balance_before,balance_after,reference_type,reference_id,idempotency_key)
                VALUES (:id,1,1,:tx,'cash_balance','BET_DEBIT',-1,2,1,'AVIATOR_BET','bet-1',:idem)
            """), {"id": ident, "tx": f"tx-{ident}", "idem": f"idem-{ident}"})
    with pytest.raises(RuntimeError, match=r"duplicate \(AVIATOR_BET, bet-1, BET_DEBIT\)"):
        _run(engine, MIGRATION.upgrade)
    assert "wallet_mode" not in {col["name"] for col in sa.inspect(engine).get_columns("aviator_bets")}
