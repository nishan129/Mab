"""Add configurable deposit payment methods."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d4e25f81c903"
down_revision: Union[str, Sequence[str], None] = "7c5e24b91a30"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "payment_methods",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("type", sa.String(length=20), nullable=False),
        sa.Column("logo_url", sa.String(length=500), nullable=True),
        sa.Column("qr_code_url", sa.String(length=500), nullable=True),
        sa.Column("instructions", sa.Text(), nullable=True),
        sa.Column("upi_id", sa.String(length=128), nullable=True),
        sa.Column("account_holder", sa.String(length=100), nullable=True),
        sa.Column("bank_name", sa.String(length=100), nullable=True),
        sa.Column("account_number", sa.String(length=255), nullable=True),
        sa.Column("ifsc_code", sa.String(length=11), nullable=True),
        sa.Column("gateway_code", sa.String(length=50), nullable=True),
        sa.Column("min_amount", sa.Numeric(15, 2), nullable=False),
        sa.Column("max_amount", sa.Numeric(15, 2), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("type IN ('UPI', 'BANK', 'GATEWAY')", name="ck_payment_methods_type"),
        sa.CheckConstraint("min_amount > 0 AND max_amount >= min_amount", name="ck_payment_methods_amount_range"),
    )
    op.create_index("ix_payment_methods_code", "payment_methods", ["code"], unique=True)
    op.create_index("ix_payment_methods_is_active", "payment_methods", ["is_active"])
    op.add_column("payment_orders", sa.Column("payment_method_id", sa.Integer(), nullable=True))
    op.add_column("payment_orders", sa.Column("payment_method_name", sa.String(length=100), nullable=True))
    op.create_foreign_key("fk_payment_orders_payment_method_id", "payment_orders", "payment_methods",
                          ["payment_method_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_payment_orders_payment_method_id", "payment_orders", ["payment_method_id"])
    op.execute("UPDATE payment_orders SET payment_method_name = pay_channel WHERE payment_method_name IS NULL")


def downgrade() -> None:
    op.drop_index("ix_payment_orders_payment_method_id", table_name="payment_orders")
    op.drop_constraint("fk_payment_orders_payment_method_id", "payment_orders", type_="foreignkey")
    op.drop_column("payment_orders", "payment_method_name")
    op.drop_column("payment_orders", "payment_method_id")
    op.drop_index("ix_payment_methods_is_active", table_name="payment_methods")
    op.drop_index("ix_payment_methods_code", table_name="payment_methods")
    op.drop_table("payment_methods")
