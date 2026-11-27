"""Persist selected deposit QR codes and reserve UTRs globally.

Revision ID: 61f0d3a9b274
Revises: ccf8862d68f9
Create Date: 2026-11-22
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "61f0d3a9b274"
down_revision: Union[str, Sequence[str], None] = "ccf8862d68f9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    columns = {column["name"] for column in inspector.get_columns("payment_orders")}
    if "qr_code" not in columns:
        op.add_column("payment_orders", sa.Column("qr_code", sa.String(length=255), nullable=True))
    if "utr_submitted_at" not in columns:
        op.add_column("payment_orders", sa.Column("utr_submitted_at", sa.DateTime(), nullable=True))
    if "deposit_utr_claims" not in inspector.get_table_names():
        op.create_table(
            "deposit_utr_claims",
            sa.Column("utr_normalized", sa.String(length=30), primary_key=True),
            sa.Column("claimed_at", sa.DateTime(), nullable=False),
        )


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "deposit_utr_claims" in inspector.get_table_names():
        op.drop_table("deposit_utr_claims")
    if "qr_code" in {column["name"] for column in inspector.get_columns("payment_orders")}:
        op.drop_column("payment_orders", "qr_code")
    if "utr_submitted_at" in {column["name"] for column in inspector.get_columns("payment_orders")}:
        op.drop_column("payment_orders", "utr_submitted_at")
