"""Complete withdrawal lifecycle and wallet audit ledger.

Revision ID: f731d0c9a2b1
Revises: 0a4b9c7d31ef
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "f731d0c9a2b1"
down_revision: Union[str, Sequence[str], None] = "0a4b9c7d31ef"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    payout_cols = {c["name"] for c in inspector.get_columns("payout_methods")}
    if "bank_name" not in payout_cols:
        op.add_column("payout_methods", sa.Column("bank_name", sa.String(100), nullable=True))
    account_col = next((c for c in inspector.get_columns("payout_methods") if c["name"] == "account_number"), None)
    if account_col and getattr(account_col["type"], "length", None) != 255:
        op.alter_column("payout_methods", "account_number", existing_type=account_col["type"], type_=sa.String(255), existing_nullable=True)
    # Encrypt legacy plaintext bank numbers during rollout. Preserve legacy keys
    # in DATA_ENCRYPTION_KEYS while any existing ciphertext still uses them.
    from app.services.wallet_service import WalletService
    payout_rows = bind.execute(sa.text("SELECT id, account_number FROM payout_methods WHERE account_number IS NOT NULL")).all()
    for payout_id, account_number in payout_rows:
        if not account_number.startswith(("enc:v1:", "enc:v2:")):
            bind.execute(sa.text("UPDATE payout_methods SET account_number = :value WHERE id = :id"),
                         {"value": WalletService._encrypt_account(account_number), "id": payout_id})
    withdrawal_cols = {c["name"] for c in inspector.get_columns("withdrawal_orders")}
    for name, column in [
        ("available_balance", sa.Column("available_balance", sa.Numeric(15, 2), nullable=True)),
        ("idempotency_key", sa.Column("idempotency_key", sa.String(128), nullable=True)),
        ("reviewed_at", sa.Column("reviewed_at", sa.DateTime(), nullable=True)),
        ("paid_at", sa.Column("paid_at", sa.DateTime(), nullable=True)),
    ]:
        if name not in withdrawal_cols:
            op.add_column("withdrawal_orders", column)
    if "idempotency_key" not in withdrawal_cols:
        op.create_unique_constraint("uq_withdrawal_orders_idempotency_key", "withdrawal_orders", ["idempotency_key"])
    if "withdrawal_ledger" not in inspector.get_table_names():
        op.create_table(
            "withdrawal_ledger",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
            sa.Column("withdrawal_id", sa.String(64), sa.ForeignKey("withdrawal_orders.order_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("transaction_type", sa.String(20), nullable=False),
            sa.Column("amount", sa.Numeric(15, 2), nullable=False),
            sa.Column("balance_after", sa.Numeric(15, 2), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_withdrawal_ledger_user_id", "withdrawal_ledger", ["user_id"])
        op.create_index("ix_withdrawal_ledger_withdrawal_id", "withdrawal_ledger", ["withdrawal_id"])


def downgrade() -> None:
    bind = op.get_bind()
    from app.services.wallet_service import WalletService
    if "withdrawal_ledger" in sa.inspect(bind).get_table_names():
        op.drop_table("withdrawal_ledger")
    cols = {c["name"] for c in sa.inspect(bind).get_columns("withdrawal_orders")}
    if "idempotency_key" in cols:
        op.drop_constraint("uq_withdrawal_orders_idempotency_key", "withdrawal_orders", type_="unique")
        op.drop_column("withdrawal_orders", "idempotency_key")
    for name in ("available_balance", "reviewed_at", "paid_at"):
        if name in cols:
            op.drop_column("withdrawal_orders", name)
    payout_cols = {c["name"] for c in sa.inspect(bind).get_columns("payout_methods")}
    payout_rows = bind.execute(sa.text("SELECT id, account_number FROM payout_methods WHERE account_number IS NOT NULL")).all()
    for payout_id, account_number in payout_rows:
        if account_number.startswith(("enc:v1:", "enc:v2:")):
            bind.execute(sa.text("UPDATE payout_methods SET account_number = :value WHERE id = :id"),
                         {"value": WalletService.decrypt_account(account_number), "id": payout_id})
    if "bank_name" in payout_cols:
        op.drop_column("payout_methods", "bank_name")
    account_col = next((c for c in sa.inspect(bind).get_columns("payout_methods") if c["name"] == "account_number"), None)
    if account_col and getattr(account_col["type"], "length", None) == 255:
        op.alter_column("payout_methods", "account_number", existing_type=account_col["type"], type_=sa.String(50), existing_nullable=True)
