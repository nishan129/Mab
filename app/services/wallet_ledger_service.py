"""Append-only wallet bucket movements and balance reconciliation."""
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestException
from app.models.wallet import Wallet, WalletEntryType, WalletLedger

BALANCE_FIELDS = {
    "cash_balance", "deposit_balance", "withdrawable_balance", "bonus_balance",
    "gullak_balance", "frozen_withdrawal",
}
ENTRY_TYPES = {item.value for item in WalletEntryType}


class WalletLedgerService:
    @staticmethod
    def post(session: Session, wallet_id: int, field: str, amount: Decimal,
             entry_type: str, transaction_id: str, reference_type: Optional[str] = None,
             reference_id: Optional[str] = None, idempotency_key: Optional[str] = None,
             created_at: Optional[datetime] = None) -> WalletLedger:
        """Apply a signed balance delta and append its audit row in the caller transaction."""
        if field not in BALANCE_FIELDS:
            raise BadRequestException("Unknown wallet balance field")
        if entry_type not in ENTRY_TYPES:
            raise BadRequestException("Unknown wallet ledger entry type")
        delta = Decimal(amount).quantize(Decimal("0.01"))
        if idempotency_key:
            existing = session.execute(select(WalletLedger).where(
                WalletLedger.wallet_id == wallet_id,
                WalletLedger.idempotency_key == idempotency_key,
                WalletLedger.field == field,
            )).scalars().first()
            if existing:
                if (existing.amount, existing.entry_type) != (delta, entry_type):
                    raise BadRequestException("Wallet ledger idempotency key conflict")
                return existing
        # transaction_id + field is the database's durable idempotency boundary.
        # It also protects retries from older callers that did not pass a separate
        # idempotency_key (and retries after a process restart).
        existing = session.execute(select(WalletLedger).where(
            WalletLedger.transaction_id == transaction_id,
            WalletLedger.field == field,
        )).scalars().first()
        if existing:
            if (existing.wallet_id != wallet_id or existing.amount != delta
                    or existing.entry_type != entry_type):
                raise BadRequestException("Wallet ledger transaction conflict")
            return existing
        wallet = session.execute(select(Wallet).where(Wallet.id == wallet_id).with_for_update()).scalars().first()
        if not wallet:
            raise BadRequestException("Wallet not found")
        # Another request can pass the first lookup while its transaction is in
        # flight, then commit while this request waits on the wallet row lock.
        # Recheck under that lock before applying the balance delta.
        if idempotency_key:
            existing = session.execute(select(WalletLedger).where(
                WalletLedger.wallet_id == wallet_id,
                WalletLedger.idempotency_key == idempotency_key,
                WalletLedger.field == field,
            )).scalars().first()
            if existing:
                if (existing.amount, existing.entry_type) != (delta, entry_type):
                    raise BadRequestException("Wallet ledger idempotency key conflict")
                return existing
        existing = session.execute(select(WalletLedger).where(
            WalletLedger.transaction_id == transaction_id,
            WalletLedger.field == field,
        )).scalars().first()
        if existing:
            if (existing.wallet_id != wallet_id or existing.amount != delta
                    or existing.entry_type != entry_type):
                raise BadRequestException("Wallet ledger transaction conflict")
            return existing
        before = Decimal(getattr(wallet, field)).quantize(Decimal("0.01"))
        after = (before + delta).quantize(Decimal("0.01"))
        if after < 0:
            raise BadRequestException("Insufficient wallet balance")
        setattr(wallet, field, after)
        row = WalletLedger(user_id=wallet.user_id, wallet_id=wallet.id, transaction_id=transaction_id,
            field=field, entry_type=entry_type, amount=delta, balance_before=before, balance_after=after,
            reference_type=reference_type, reference_id=reference_id,
            idempotency_key=idempotency_key, created_at=created_at or datetime.utcnow())
        session.add(row)
        session.flush()
        return row

    @staticmethod
    def reconcile(session: Session, wallet_id: Optional[int] = None):
        """Compare every stored balance with its ledger opening value plus movements."""
        query = select(Wallet)
        if wallet_id is not None:
            query = query.where(Wallet.id == wallet_id)
        report = []
        for wallet in session.execute(query.order_by(Wallet.id)).scalars():
            buckets = {}
            for field in sorted(BALANCE_FIELDS):
                rows = session.execute(select(WalletLedger).where(
                    WalletLedger.wallet_id == wallet.id, WalletLedger.field == field,
                ).order_by(WalletLedger.id)).scalars().all()
                ledger_balance = sum((Decimal(row.amount) for row in rows), Decimal("0.00"))
                opening_balance = Decimal(rows[0].balance_before) if rows else Decimal("0.00")
                expected = (opening_balance + ledger_balance).quantize(Decimal("0.01"))
                current = Decimal(getattr(wallet, field)).quantize(Decimal("0.01"))
                buckets[field] = {"wallet": current, "ledger": expected}
            mismatches = {field: values for field, values in buckets.items() if values["wallet"] != values["ledger"]}
            report.append({"walletId": wallet.id, "userId": wallet.user_id,
                "buckets": buckets, "mismatches": mismatches})
        return report
