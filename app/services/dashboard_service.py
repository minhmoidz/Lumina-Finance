"""
Dashboard Service — Aggregates data for the Flutter dashboard
"""
from datetime import datetime, date, timezone
from typing import Optional

from sqlalchemy import select, func, and_, extract
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.transaction import Transaction, TransactionType, TransactionStatus
from app.models.bank_account import BankAccount
from app.models.business_profile import BusinessProfile
from app.services.tax_engine import TaxEngine


class DashboardService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_dashboard_data(self, user_id: str, year: int = None) -> dict:
        """Build full dashboard payload matching Flutter DashboardScreen."""
        year = year or datetime.now().year

        # Get business profile
        profile = (await self.db.execute(
            select(BusinessProfile).where(BusinessProfile.user_id == user_id)
        )).scalar_one_or_none()

        industry_code = profile.industry_code if profile else "56"
        tax_threshold = float(profile.tax_threshold) if profile else 500_000_000

        # 1. Tax summary
        tax_summary = await self._build_tax_summary(user_id, year, industry_code, tax_threshold)

        # 2. Monthly revenue (last 6 months)
        monthly_revenue = await self._get_monthly_revenue(user_id, year)

        # 3. Recent transactions
        recent_txns = await self._get_recent_transactions(user_id, limit=5)

        # 4. Unconfirmed count
        unconfirmed = await self._count_unconfirmed(user_id)

        # 5. Linked bank accounts
        accounts = await self._get_bank_accounts(user_id)

        return {
            "tax_summary": tax_summary,
            "monthly_revenue": monthly_revenue,
            "recent_transactions": recent_txns,
            "unconfirmed_count": unconfirmed,
            "linked_accounts": accounts,
        }

    async def _build_tax_summary(
        self, user_id: str, year: int, industry_code: str, threshold: float
    ) -> dict:
        """Build tax summary matching Flutter TaxSummary entity."""
        # Annual revenue
        annual_revenue = (await self.db.execute(
            select(func.coalesce(func.sum(Transaction.amount), 0)).where(
                and_(
                    Transaction.user_id == user_id,
                    Transaction.type == TransactionType.INCOME,
                    extract("year", Transaction.transaction_date) == year,
                )
            )
        )).scalar() or 0

        # Annual expense
        annual_expense = (await self.db.execute(
            select(func.coalesce(func.sum(Transaction.amount), 0)).where(
                and_(
                    Transaction.user_id == user_id,
                    Transaction.type == TransactionType.EXPENSE,
                    extract("year", Transaction.transaction_date) == year,
                )
            )
        )).scalar() or 0

        annual_revenue = float(annual_revenue)
        annual_expense = float(annual_expense)
        profit = annual_revenue - annual_expense

        # Tax estimation using dynamic engine
        tax_engine = TaxEngine(self.db)
        try:
            estimate = await tax_engine.estimate(annual_revenue, industry_code)
        except Exception:
            estimate = {"vat_amount": 0, "pit_amount": 0, "total_tax": 0, "vat_rate": 0.01, "pit_rate": 0.005}

        # Days until next quarter deadline
        now = datetime.now()
        current_quarter = (now.month - 1) // 3 + 1
        quarter_deadlines = {1: date(year, 4, 30), 2: date(year, 7, 30),
                            3: date(year, 10, 30), 4: date(year + 1, 1, 30)}
        next_deadline = quarter_deadlines.get(current_quarter, date(year + 1, 1, 30))
        days_until = (next_deadline - now.date()).days

        progress = min(annual_revenue / threshold, 1.0) if threshold > 0 else 0

        return {
            "annual_revenue": annual_revenue,
            "annual_expense": annual_expense,
            "annual_profit": profit,
            "tax_threshold": threshold,
            "threshold_progress": round(progress, 4),
            "remaining_to_threshold": max(0, threshold - annual_revenue),
            "is_above_threshold": annual_revenue >= threshold,
            "estimated_vat": estimate.get("vat_amount", 0),
            "estimated_pit": estimate.get("pit_amount", 0),
            "total_estimated_tax": estimate.get("total_tax", 0),
            "days_until_deadline": max(0, days_until),
            "current_quarter": f"Q{current_quarter}/{year}",
            "vat_rate": estimate.get("vat_rate", 0.01),
            "pit_rate": estimate.get("pit_rate", 0.005),
        }

    async def _get_monthly_revenue(self, user_id: str, year: int) -> list[dict]:
        """Get monthly revenue/expense for chart (last 6 months)."""
        now = datetime.now()
        months = []
        for i in range(5, -1, -1):
            m = now.month - i
            y = year
            if m <= 0:
                m += 12
                y -= 1

            revenue = (await self.db.execute(
                select(func.coalesce(func.sum(Transaction.amount), 0)).where(
                    and_(
                        Transaction.user_id == user_id,
                        Transaction.type == TransactionType.INCOME,
                        extract("year", Transaction.transaction_date) == y,
                        extract("month", Transaction.transaction_date) == m,
                    )
                )
            )).scalar() or 0

            expense = (await self.db.execute(
                select(func.coalesce(func.sum(Transaction.amount), 0)).where(
                    and_(
                        Transaction.user_id == user_id,
                        Transaction.type == TransactionType.EXPENSE,
                        extract("year", Transaction.transaction_date) == y,
                        extract("month", Transaction.transaction_date) == m,
                    )
                )
            )).scalar() or 0

            months.append({
                "month": m, "year": y,
                "revenue": float(revenue), "expense": float(expense),
                "profit": float(revenue) - float(expense),
            })
        return months

    async def _get_recent_transactions(self, user_id: str, limit: int = 5) -> list:
        result = await self.db.execute(
            select(Transaction)
            .where(Transaction.user_id == user_id)
            .order_by(Transaction.transaction_date.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def _count_unconfirmed(self, user_id: str) -> int:
        result = await self.db.execute(
            select(func.count()).where(
                and_(
                    Transaction.user_id == user_id,
                    Transaction.status.in_([
                        TransactionStatus.RAW,
                        TransactionStatus.NORMALIZED,
                        TransactionStatus.CLASSIFIED,
                    ]),
                )
            )
        )
        return result.scalar() or 0

    async def _get_bank_accounts(self, user_id: str) -> list:
        result = await self.db.execute(
            select(BankAccount).where(
                and_(BankAccount.user_id == user_id, BankAccount.is_active == True)  # noqa: E712
            )
        )
        return list(result.scalars().all())
