"""
╔══════════════════════════════════════════════════════════════╗
║  TAX ENGINE — Dynamic Tax Calculation Service               ║
║  ─────────────────────────────────────────────               ║
║  • NO hardcoded tax formulas                                ║
║  • All rules loaded from `tax_rules` table at runtime       ║
║  • Supports multi-industry, date-based rule versioning      ║
║  • Snapshots applied rates into `tax_calculations` table    ║
╚══════════════════════════════════════════════════════════════╝
"""
import json
from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger

from app.models.tax_rule import TaxRule
from app.models.tax_calculation import TaxCalculation
from app.models.audit_log import AuditLog
from app.core.exceptions import TaxRuleNotFoundException


class TaxEngine:
    """
    Database-driven tax calculation engine.

    Usage:
        engine = TaxEngine(db_session)
        result = await engine.calculate(
            user_id="...",
            revenue=85_000_000,
            expense=32_000_000,
            industry_code="56",
            calculation_date=date.today(),
        )
    """

    def __init__(self, db: AsyncSession):
        self.db = db

    # ─── Core: Find Applicable Tax Rule ──────────────────────

    async def get_applicable_rule(
        self, industry_code: str, calculation_date: date
    ) -> TaxRule:
        """
        Find the most recent active tax rule for a given industry code
        that is effective on the specified date.
        """
        stmt = (
            select(TaxRule)
            .where(
                and_(
                    TaxRule.industry_code == industry_code,
                    TaxRule.is_active == True,  # noqa: E712
                    TaxRule.effective_date <= calculation_date,
                )
            )
            .where(
                # Either no expiry or not yet expired
                (TaxRule.expiry_date == None) | (TaxRule.expiry_date >= calculation_date)  # noqa: E711
            )
            .order_by(TaxRule.effective_date.desc())
            .limit(1)
        )

        result = await self.db.execute(stmt)
        rule = result.scalar_one_or_none()

        if rule is None:
            logger.error(f"No tax rule found for industry={industry_code}, date={calculation_date}")
            raise TaxRuleNotFoundException(industry_code)

        logger.info(
            f"Tax rule resolved: {rule.rule_code} "
            f"(VAT={rule.vat_rate}, PIT={rule.pit_rate}) "
            f"for industry={industry_code}"
        )
        return rule

    # ─── Core: Calculate Tax ─────────────────────────────────

    async def calculate(
        self,
        user_id: str,
        revenue: float,
        industry_code: str,
        expense: float = 0,
        calculation_date: Optional[date] = None,
        transaction_id: Optional[str] = None,
        period_year: Optional[int] = None,
        period_quarter: Optional[int] = None,
        period_month: Optional[int] = None,
    ) -> TaxCalculation:
        """
        Calculate taxes using database-driven rules.

        Process:
        1. Look up applicable TaxRule by industry_code + date
        2. Apply VAT rate to revenue → vat_amount
        3. Apply PIT rate to revenue → pit_amount
        4. Total = vat_amount + pit_amount
        5. Persist result with rate snapshots for audit trail
        """
        calc_date = calculation_date or date.today()

        # Step 1: Resolve tax rule from DB
        rule = await self.get_applicable_rule(industry_code, calc_date)

        # Step 2: Calculate — rates come from DB, NOT hardcoded
        vat_amount = revenue * float(rule.vat_rate)
        pit_amount = revenue * float(rule.pit_rate)
        total_tax = vat_amount + pit_amount

        logger.info(
            f"Tax calculated: revenue={revenue:,.0f}, "
            f"VAT={vat_amount:,.0f} ({rule.vat_rate}), "
            f"PIT={pit_amount:,.0f} ({rule.pit_rate}), "
            f"total={total_tax:,.0f}"
        )

        # Step 3: Persist calculation with rate snapshots
        calculation = TaxCalculation(
            user_id=user_id,
            transaction_id=transaction_id,
            tax_rule_id=rule.id,
            revenue=revenue,
            expense=expense,
            vat_amount=vat_amount,
            pit_amount=pit_amount,
            total_tax=total_tax,
            vat_rate_applied=float(rule.vat_rate),
            pit_rate_applied=float(rule.pit_rate),
            period_year=period_year or calc_date.year,
            period_quarter=period_quarter or ((calc_date.month - 1) // 3 + 1),
            period_month=period_month or calc_date.month,
            calculation_note=(
                f"Rule: {rule.rule_code} | "
                f"Ref: {rule.legal_reference or 'N/A'} | "
                f"Threshold: {rule.revenue_threshold:,.0f}"
            ),
        )
        self.db.add(calculation)

        # Step 4: Audit log
        audit = AuditLog(
            user_id=user_id,
            action="tax.calculated",
            resource_type="tax_calculation",
            resource_id=calculation.id,
            new_value=json.dumps({
                "revenue": revenue,
                "vat_rate": float(rule.vat_rate),
                "pit_rate": float(rule.pit_rate),
                "vat_amount": vat_amount,
                "pit_amount": pit_amount,
                "total_tax": total_tax,
                "rule_code": rule.rule_code,
            }),
            description=f"Tax calculated using rule {rule.rule_code}",
        )
        self.db.add(audit)

        await self.db.flush()
        return calculation

    # ─── Estimate: Quick calculation without persisting ───────

    async def estimate(
        self,
        revenue: float,
        industry_code: str,
        calculation_date: Optional[date] = None,
    ) -> dict:
        """
        Quick tax estimation WITHOUT saving to DB.
        Used for dashboard preview / what-if scenarios.
        """
        calc_date = calculation_date or date.today()
        rule = await self.get_applicable_rule(industry_code, calc_date)

        vat_amount = revenue * float(rule.vat_rate)
        pit_amount = revenue * float(rule.pit_rate)
        total_tax = vat_amount + pit_amount

        return {
            "revenue": revenue,
            "vat_rate": float(rule.vat_rate),
            "pit_rate": float(rule.pit_rate),
            "vat_amount": round(vat_amount, 2),
            "pit_amount": round(pit_amount, 2),
            "total_tax": round(total_tax, 2),
            "rule_code": rule.rule_code,
            "legal_reference": rule.legal_reference,
            "revenue_threshold": float(rule.revenue_threshold),
            "is_above_threshold": revenue >= float(rule.revenue_threshold),
        }

    # ─── Period Summary: Aggregate for quarterly reporting ───

    async def calculate_period_summary(
        self,
        user_id: str,
        industry_code: str,
        total_revenue: float,
        total_expense: float,
        year: int,
        quarter: int,
    ) -> TaxCalculation:
        """
        Calculate aggregate tax for an entire quarter.
        Used for tax filing (tờ khai thuế).
        """
        return await self.calculate(
            user_id=user_id,
            revenue=total_revenue,
            expense=total_expense,
            industry_code=industry_code,
            period_year=year,
            period_quarter=quarter,
        )
