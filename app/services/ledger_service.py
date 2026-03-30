"""
╔══════════════════════════════════════════════════════════════╗
║  LEDGER SERVICE — Automatic accounting book generation      ║
║  ─────────────────────────────────────────────               ║
║  Generates S1 (Revenue), S6 (Cash), S7 (Bank) entries      ║
║  when transactions are confirmed.                           ║
║  Per Thông tư 88/2021/TT-BTC                               ║
╚══════════════════════════════════════════════════════════════╝
"""
from datetime import datetime

from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger

from app.models.transaction import Transaction, TransactionType, PaymentMethod
from app.models.ledger_entry import LedgerEntry, LedgerType


class LedgerService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def generate_entries(self, transaction: Transaction) -> list[LedgerEntry]:
        """
        Auto-generate ledger entries when a transaction is confirmed.

        Rules:
        - Income transactions → S1 (Revenue ledger)
        - Cash transactions → S6 (Cash ledger)
        - Bank transactions → S7 (Bank ledger)
        - A transaction may appear in multiple ledgers (e.g. bank income → S1 + S7)
        """
        entries = []
        tx_date = transaction.transaction_date
        year = tx_date.year
        month = tx_date.month
        quarter = (month - 1) // 3 + 1
        is_income = transaction.type == TransactionType.INCOME
        amount = float(transaction.amount)

        # ─── S1: Revenue Ledger ──────────────────────────
        if is_income:
            s1_entry = LedgerEntry(
                user_id=transaction.user_id,
                transaction_id=transaction.id,
                ledger_type=LedgerType.S1,
                entry_date=tx_date,
                description=transaction.description,
                debit=0,
                credit=amount,
                balance=await self._calc_running_balance(
                    transaction.user_id, LedgerType.S1, amount, is_credit=True
                ),
                period_year=year,
                period_quarter=quarter,
                period_month=month,
                reference_number=transaction.bank_reference,
            )
            self.db.add(s1_entry)
            entries.append(s1_entry)

        # ─── S6: Cash Ledger ────────────────────────────
        if transaction.payment_method == PaymentMethod.CASH:
            s6_entry = LedgerEntry(
                user_id=transaction.user_id,
                transaction_id=transaction.id,
                ledger_type=LedgerType.S6,
                entry_date=tx_date,
                description=transaction.description,
                debit=amount if is_income else 0,
                credit=0 if is_income else amount,
                balance=await self._calc_running_balance(
                    transaction.user_id, LedgerType.S6,
                    amount, is_credit=not is_income
                ),
                period_year=year,
                period_quarter=quarter,
                period_month=month,
            )
            self.db.add(s6_entry)
            entries.append(s6_entry)

        # ─── S7: Bank Ledger ────────────────────────────
        if transaction.payment_method in (PaymentMethod.BANK, PaymentMethod.MOMO, PaymentMethod.VISA):
            s7_entry = LedgerEntry(
                user_id=transaction.user_id,
                transaction_id=transaction.id,
                ledger_type=LedgerType.S7,
                entry_date=tx_date,
                description=transaction.description,
                debit=amount if is_income else 0,
                credit=0 if is_income else amount,
                balance=await self._calc_running_balance(
                    transaction.user_id, LedgerType.S7,
                    amount, is_credit=not is_income
                ),
                period_year=year,
                period_quarter=quarter,
                period_month=month,
                reference_number=transaction.bank_reference,
            )
            self.db.add(s7_entry)
            entries.append(s7_entry)

        await self.db.flush()
        logger.info(
            f"Generated {len(entries)} ledger entries for tx {transaction.id}: "
            f"{[e.ledger_type.value for e in entries]}"
        )
        return entries

    async def get_ledger(
        self, user_id: str, ledger_type: LedgerType,
        year: int, quarter: int
    ) -> list[LedgerEntry]:
        """Get all ledger entries for a specific type and period."""
        stmt = (
            select(LedgerEntry)
            .where(
                and_(
                    LedgerEntry.user_id == user_id,
                    LedgerEntry.ledger_type == ledger_type,
                    LedgerEntry.period_year == year,
                    LedgerEntry.period_quarter == quarter,
                )
            )
            .order_by(LedgerEntry.entry_date.asc())
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_ledger_summary(
        self, user_id: str, ledger_type: LedgerType,
        year: int, quarter: int
    ) -> dict:
        """Get summary statistics for a ledger."""
        entries = await self.get_ledger(user_id, ledger_type, year, quarter)

        total_debit = sum(float(e.debit) for e in entries)
        total_credit = sum(float(e.credit) for e in entries)
        closing = total_debit - total_credit

        return {
            "ledger_type": ledger_type.value,
            "period_year": year,
            "period_quarter": quarter,
            "opening_balance": 0,  # TODO: carry forward from previous period
            "total_debit": total_debit,
            "total_credit": total_credit,
            "closing_balance": closing,
            "entry_count": len(entries),
        }

    async def _calc_running_balance(
        self, user_id: str, ledger_type: LedgerType,
        amount: float, is_credit: bool
    ) -> float:
        """Calculate the running balance for a ledger."""
        stmt = select(
            func.coalesce(func.sum(LedgerEntry.debit), 0),
            func.coalesce(func.sum(LedgerEntry.credit), 0),
        ).where(
            and_(
                LedgerEntry.user_id == user_id,
                LedgerEntry.ledger_type == ledger_type,
            )
        )
        result = await self.db.execute(stmt)
        row = result.one()
        total_debit = float(row[0])
        total_credit = float(row[1])
        current_balance = total_debit - total_credit

        if is_credit:
            return current_balance - amount
        return current_balance + amount
