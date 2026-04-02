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
from app.models.user import User
from app.services.tax_engine import TaxEngineService


class DashboardService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_dashboard_data(self, user_id: str, year: int = None) -> dict:
        """Build full dashboard payload. Always includes onboarding_status for app routing."""
        year = year or datetime.now().year

        # 0. User + onboarding state
        user = await self.db.get(User, user_id)
        onboarding_completed = user.onboarding_completed if user else False
        onboarding_step = user.onboarding_step if user else 0

        # 1. Business profile (eager-loads active_tax_rule)
        profile = (await self.db.execute(
            select(BusinessProfile).where(BusinessProfile.user_id == user_id)
        )).scalar_one_or_none()

        industry_code = profile.industry_code if profile else "99"
        tax_threshold = float(profile.tax_threshold) if profile else 500_000_000

        # Build business profile payload
        rule = profile.active_tax_rule if profile else None
        business_profile_data = None
        if profile:
            business_profile_data = {
                "business_name": profile.business_name,
                "industry_code": profile.industry_code,
                "industry_name": profile.industry_name,
                "tax_id": profile.tax_id,
                "city": profile.city,
                "tier": profile.tier,
                "active_tax_rule": {
                    "rule_code": rule.rule_code,
                    "rule_name": rule.rule_name,
                    "vat_rate": float(rule.vat_rate),
                    "pit_rate": float(rule.pit_rate),
                    "vat_display": f"{float(rule.vat_rate)*100:.0f}%",
                    "pit_display": f"{float(rule.pit_rate)*100:.1f}%",
                    "tax_threshold": float(rule.exempt_threshold),
                    "legal_reference": rule.legal_reference,
                } if rule else None,
            }

        # 2. Tax summary
        tax_summary = await self._build_tax_summary(user_id, year, industry_code, tax_threshold)

        # 3. Monthly revenue (last 6 months)
        monthly_revenue = await self._get_monthly_revenue(user_id, year)

        # 4. Recent transactions
        recent_txns = await self._get_recent_transactions(user_id, limit=5)

        # 5. Unconfirmed count
        unconfirmed = await self._count_unconfirmed(user_id)

        # 6. Linked bank accounts
        accounts = await self._get_bank_accounts(user_id)

        return {
            # Onboarding — App dùng để biết hiển màn nào
            "onboarding_completed": onboarding_completed,
            "onboarding_step": onboarding_step,
            # Business profile + thuế suất đang áp
            "business_profile": business_profile_data,
            # Finance data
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
        tax_engine = TaxEngineService(self.db)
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
        txns = result.scalars().all()
        return [
            {
                "id": str(t.id),
                "description": t.description,
                "amount": float(t.amount),
                "type": t.type.value if hasattr(t.type, 'value') else str(t.type),
                "status": t.status.value if hasattr(t.status, 'value') else str(t.status),
                "transaction_date": t.transaction_date.isoformat() if t.transaction_date else None,
                "category_label": t.category_label,
                "note": t.note,
                "payment_method": t.payment_method,
                "receipt_url": t.receipt_url,
            }
            for t in txns
        ]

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
        accounts = result.scalars().all()
        return [
            {
                "id": str(a.id),
                "bank_name": a.bank_name,
                "bank_code": a.bank_code,
                "account_number": f"****{a.account_number[-4:]}" if a.account_number and len(a.account_number) > 4 else a.account_number,
                "account_name": a.account_name,
                "webhook_provider": a.webhook_provider,
                "is_active": a.is_active,
                "current_balance": float(a.current_balance) if a.current_balance else 0.0,
            }
            for a in accounts
        ]
