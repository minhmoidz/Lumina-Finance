"""
Transaction Service — Full lifecycle management.

Pipeline: raw → normalized → classified → confirmed → booked
Triggers: tax calculation + ledger generation on confirm.
"""
import json
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select, func, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger

from app.models.transaction import (
    Transaction, TransactionType, TransactionStatus,
    TransactionCategory, TransactionSource, PaymentMethod, VALID_TRANSITIONS,
)
from app.models.audit_log import AuditLog
from app.models.business_profile import BusinessProfile
from app.schemas.transaction import (
    TransactionCreate, TransactionUpdate, TransactionClassify,
    TransactionFilter, TransactionResponse, TransactionSummary,
)
from app.services.tax_engine import TaxEngineService
from app.services.ledger_service import LedgerService
from app.core.exceptions import (
    NotFoundException, InvalidTransactionStateException, BadRequestException,
)


class TransactionService:
    def __init__(self, db: AsyncSession):
        self.db = db

    # ─── CREATE: Manual Transaction ──────────────────────────

    async def create_transaction(
        self, user_id: str, data: TransactionCreate, source: str = "manual"
    ) -> Transaction:
        """
        Create a manual or OCR transaction.
        Manual transactions start at 'classified' state (user already categorized).
        OCR transactions start at 'classified' state too (AI already categorized).
        """
        # Map Flutter category to classification
        category = self._map_category(data.type, data.category_label)

        # Determine transaction source
        source_enum = TransactionSource(source) if source in [s.value for s in TransactionSource] else TransactionSource.MANUAL

        tx = Transaction(
            user_id=user_id,
            description=data.description,
            amount=data.amount,
            type=TransactionType(data.type.value),
            status=TransactionStatus.CLASSIFIED,  # Manual/OCR = already classified
            category=category,
            category_label=data.category_label,
            source=source_enum,
            payment_method=PaymentMethod(data.payment_method.value),
            transaction_date=data.transaction_date,
            note=data.note,
            receipt_url=data.receipt_url,
            bank_account_id=data.bank_account_id,
        )

        # ── Auto Tax Estimate cho giao dịch THU ─────────────────────────
        if data.type.value == "income":
            await self._apply_tax_estimate(tx, user_id)

        self.db.add(tx)

        # Audit
        await self._audit(user_id, "transaction.created", "transaction", tx.id,
                          new_value=json.dumps({"amount": data.amount, "type": data.type.value}))

        await self.db.flush()
        logger.info(f"Transaction created: {tx.id} ({data.description[:50]}) | tax_estimate={tx.estimated_tax_total}")
        return tx

    # ─── READ: List with filters ─────────────────────────────

    async def get_transactions(
        self, user_id: str, filters: TransactionFilter
    ) -> tuple[list[Transaction], int]:
        """Get filtered, paginated transactions for a user."""
        stmt = select(Transaction).where(Transaction.user_id == user_id)

        # Apply filters
        if filters.type:
            stmt = stmt.where(Transaction.type == filters.type.value)
        if filters.status:
            stmt = stmt.where(Transaction.status == filters.status.value)
        if filters.category:
            stmt = stmt.where(Transaction.category == filters.category.value)
        if filters.payment_method:
            stmt = stmt.where(Transaction.payment_method == filters.payment_method.value)
        if filters.date_from:
            stmt = stmt.where(Transaction.transaction_date >= filters.date_from)
        if filters.date_to:
            stmt = stmt.where(Transaction.transaction_date <= filters.date_to)
        if filters.search:
            search_term = f"%{filters.search}%"
            stmt = stmt.where(
                or_(
                    Transaction.description.ilike(search_term),
                    Transaction.category_label.ilike(search_term),
                    Transaction.note.ilike(search_term),
                )
            )

        # Count total
        count_stmt = select(func.count()).select_from(stmt.subquery())
        total = (await self.db.execute(count_stmt)).scalar() or 0

        # Paginate
        stmt = stmt.order_by(Transaction.transaction_date.desc())
        stmt = stmt.offset((filters.page - 1) * filters.page_size).limit(filters.page_size)

        result = await self.db.execute(stmt)
        transactions = list(result.scalars().all())

        return transactions, total

    # ─── READ: Single ────────────────────────────────────────

    async def get_transaction(self, user_id: str, tx_id: str) -> Transaction:
        stmt = select(Transaction).where(
            and_(Transaction.id == tx_id, Transaction.user_id == user_id)
        )
        result = await self.db.execute(stmt)
        tx = result.scalar_one_or_none()
        if tx is None:
            raise NotFoundException("Transaction", tx_id)
        return tx

    # ─── UPDATE ──────────────────────────────────────────────

    async def update_transaction(
        self, user_id: str, tx_id: str, data: TransactionUpdate
    ) -> Transaction:
        tx = await self.get_transaction(user_id, tx_id)

        # Only allow updates before confirmation
        if tx.status in (TransactionStatus.CONFIRMED, TransactionStatus.BOOKED):
            raise BadRequestException("Cannot update a confirmed/booked transaction")

        old_values = {}
        update_data = data.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            old_values[field] = getattr(tx, field)
            if isinstance(value, type) and hasattr(value, 'value'):
                setattr(tx, field, value.value)
            else:
                setattr(tx, field, value)

        await self._audit(user_id, "transaction.updated", "transaction", tx_id,
                          old_value=json.dumps(old_values, default=str),
                          new_value=json.dumps(update_data, default=str))

        await self.db.flush()
        return tx

    # ─── DELETE ──────────────────────────────────────────────

    async def delete_transaction(self, user_id: str, tx_id: str) -> None:
        tx = await self.get_transaction(user_id, tx_id)
        if tx.status == TransactionStatus.BOOKED:
            raise BadRequestException("Cannot delete a booked transaction")

        await self._audit(user_id, "transaction.deleted", "transaction", tx_id)
        await self.db.delete(tx)
        await self.db.flush()

    # ─── CLASSIFY: User confirms category ────────────────────

    async def classify_transaction(
        self, user_id: str, tx_id: str, data: TransactionClassify
    ) -> Transaction:
        tx = await self.get_transaction(user_id, tx_id)

        if not tx.can_transition_to(TransactionStatus.CLASSIFIED):
            raise InvalidTransactionStateException(tx.status.value, "classified")

        old_category = tx.category.value
        tx.category = TransactionCategory(data.category.value)
        tx.category_label = data.category_label
        tx.status = TransactionStatus.CLASSIFIED

        await self._audit(user_id, "transaction.classified", "transaction", tx_id,
                          old_value=json.dumps({"category": old_category}),
                          new_value=json.dumps({"category": data.category.value}))

        await self.db.flush()
        return tx

    # ─── CONFIRM: Triggers tax calc + ledger generation ──────

    async def confirm_transactions(
        self, user_id: str, transaction_ids: list[str], industry_code: str
    ) -> list[Transaction]:
        """
        Confirm classified transactions → triggers:
        1. Status → CONFIRMED
        2. Tax calculation via TaxEngineService
        3. Ledger entry generation via LedgerService
        """
        tax_engine = TaxEngineService(self.db)
        ledger_service = LedgerService(self.db)
        confirmed = []

        for tx_id in transaction_ids:
            tx = await self.get_transaction(user_id, tx_id)

            if not tx.can_transition_to(TransactionStatus.CONFIRMED):
                logger.warning(f"Skipping tx {tx_id}: cannot transition from {tx.status}")
                continue

            # 1. Update status
            tx.status = TransactionStatus.CONFIRMED
            tx.confirmed_at = datetime.now(timezone.utc)

            # 2. Tax calculation (for income transactions)
            if tx.type == TransactionType.INCOME:
                await tax_engine.calculate(
                    user_id=user_id,
                    revenue=float(tx.amount),
                    industry_code=industry_code,
                    transaction_id=tx.id,
                    calculation_date=tx.transaction_date.date()
                    if isinstance(tx.transaction_date, datetime)
                    else tx.transaction_date,
                )

            # 3. Generate ledger entries
            await ledger_service.generate_entries(tx)

            # 4. Transition to booked
            tx.status = TransactionStatus.BOOKED
            tx.booked_at = datetime.now(timezone.utc)

            await self._audit(user_id, "transaction.confirmed", "transaction", tx_id,
                              new_value=json.dumps({"status": "booked"}))

            confirmed.append(tx)

        await self.db.flush()
        logger.info(f"Confirmed {len(confirmed)}/{len(transaction_ids)} transactions")
        return confirmed

    # ─── SUMMARY: Stats for UI header ────────────────────────

    async def get_summary(self, user_id: str) -> TransactionSummary:
        """Get transaction summary stats for the transactions screen header."""
        base = select(Transaction).where(Transaction.user_id == user_id)

        total = (await self.db.execute(
            select(func.count()).select_from(base.subquery())
        )).scalar() or 0

        confirmed = (await self.db.execute(
            select(func.count()).select_from(
                base.where(Transaction.status == TransactionStatus.CONFIRMED).subquery()
            )
        )).scalar() or 0

        pending = (await self.db.execute(
            select(func.count()).select_from(
                base.where(Transaction.status.in_([
                    TransactionStatus.RAW, TransactionStatus.NORMALIZED, TransactionStatus.CLASSIFIED
                ])).subquery()
            )
        )).scalar() or 0

        income = (await self.db.execute(
            select(func.coalesce(func.sum(Transaction.amount), 0)).where(
                and_(Transaction.user_id == user_id, Transaction.type == TransactionType.INCOME)
            )
        )).scalar() or 0

        expense = (await self.db.execute(
            select(func.coalesce(func.sum(Transaction.amount), 0)).where(
                and_(Transaction.user_id == user_id, Transaction.type == TransactionType.EXPENSE)
            )
        )).scalar() or 0

        return TransactionSummary(
            total_count=total,
            confirmed_count=confirmed,
            pending_count=pending,
            total_income=float(income),
            total_expense=float(expense),
            net=float(income) - float(expense),
        )

    # ─── HELPERS ─────────────────────────────────────────────

    def _map_category(self, tx_type: str, label: str) -> TransactionCategory:
        """Map Flutter category labels to TransactionCategory enum."""
        income_map = {"Bán hàng": TransactionCategory.REVENUE, "Bán online": TransactionCategory.REVENUE,
                      "Dịch vụ": TransactionCategory.REVENUE}
        expense_map = {"Nguyên liệu": TransactionCategory.EXPENSE, "Chi phí cố định": TransactionCategory.EXPENSE,
                       "Nhân sự": TransactionCategory.EXPENSE, "Vật tư": TransactionCategory.EXPENSE,
                       "Sửa chữa": TransactionCategory.EXPENSE}

        if tx_type == "income":
            return income_map.get(label, TransactionCategory.REVENUE)
        return expense_map.get(label, TransactionCategory.EXPENSE)

    async def _audit(self, user_id: str, action: str, resource_type: str,
                     resource_id: str, old_value: str = None, new_value: str = None):
        log = AuditLog(
            user_id=user_id, action=action, resource_type=resource_type,
            resource_id=resource_id, old_value=old_value, new_value=new_value,
        )
        self.db.add(log)

    async def _apply_tax_estimate(self, tx: Transaction, user_id: str) -> None:
        """
        Tự động tính thuế ước tính cho giao dịch THU.
        Đọc BusinessProfile.active_tax_rule để biết VAT rate và PIT rate.
        Chỉ áp dụng nếu user đã hoàn thành onboarding (có BusinessProfile).
        """
        try:
            from sqlalchemy import select as sa_select
            result = await self.db.execute(
                sa_select(BusinessProfile).where(BusinessProfile.user_id == user_id)
            )
            profile = result.scalar_one_or_none()

            if not profile or not profile.active_tax_rule:
                # User chưa setup profile → bỏ qua estimate
                return

            rule = profile.active_tax_rule
            amount = float(tx.amount)

            tx.estimated_vat = round(amount * float(rule.vat_rate), 2)
            tx.estimated_pit = round(amount * float(rule.pit_rate), 2)
            tx.estimated_tax_total = round(tx.estimated_vat + tx.estimated_pit, 2)
            tx.tax_rule_id = rule.id

        except Exception as e:
            # Lỗi estimate không được làm fail cả transaction
            logger.warning(f"Tax estimate failed for user={user_id}: {e}")
