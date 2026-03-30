"""
Tax API — Rules management, estimation, calculations
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.schemas.tax import (
    TaxRuleCreate, TaxRuleUpdate, TaxRuleResponse,
    TaxEstimateRequest, TaxSummaryResponse, TaxCalculationResponse,
)
from app.schemas.common import APIResponse
from app.services.tax_engine import TaxEngine
from app.models.user import User
from app.models.tax_rule import TaxRule
from app.models.tax_calculation import TaxCalculation
from app.core.exceptions import NotFoundException

router = APIRouter(prefix="/tax", tags=["Tax Engine"])


@router.get("/rules", response_model=APIResponse[list[TaxRuleResponse]])
async def list_tax_rules(
    industry_code: Optional[str] = Query(None),
    active_only: bool = Query(True),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List all tax rules (optionally filtered by industry)."""
    stmt = select(TaxRule)
    if industry_code:
        stmt = stmt.where(TaxRule.industry_code == industry_code)
    if active_only:
        stmt = stmt.where(TaxRule.is_active == True)  # noqa: E712
    stmt = stmt.order_by(TaxRule.effective_date.desc())

    result = await db.execute(stmt)
    rules = list(result.scalars().all())
    return APIResponse(data=[TaxRuleResponse.model_validate(r) for r in rules])


@router.post("/rules", response_model=APIResponse[TaxRuleResponse])
async def create_tax_rule(
    data: TaxRuleCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Create a new tax rule (admin only in production)."""
    rule = TaxRule(
        rule_name=data.rule_name,
        rule_code=data.rule_code,
        industry_code=data.industry_code,
        industry_name=data.industry_name,
        vat_rate=data.vat_rate,
        pit_rate=data.pit_rate,
        revenue_threshold=data.revenue_threshold,
        effective_date=data.effective_date,
        expiry_date=data.expiry_date,
        legal_reference=data.legal_reference,
        description=data.description,
    )
    db.add(rule)
    await db.flush()
    return APIResponse(
        data=TaxRuleResponse.model_validate(rule),
        message="Tax rule created",
    )


@router.put("/rules/{rule_id}", response_model=APIResponse[TaxRuleResponse])
async def update_tax_rule(
    rule_id: str,
    data: TaxRuleUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Update a tax rule."""
    rule = await db.get(TaxRule, rule_id)
    if not rule:
        raise NotFoundException("Tax rule", rule_id)

    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(rule, field, value)

    await db.flush()
    return APIResponse(
        data=TaxRuleResponse.model_validate(rule),
        message="Tax rule updated",
    )


@router.post("/estimate", response_model=APIResponse[dict])
async def estimate_tax(
    data: TaxEstimateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Quick tax estimation (no persistence)."""
    engine = TaxEngine(db)
    result = await engine.estimate(data.revenue, data.industry_code)
    return APIResponse(data=result, message="Tax estimated")


@router.post("/calculate", response_model=APIResponse[TaxCalculationResponse])
async def calculate_tax(
    data: TaxEstimateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Full tax calculation — persisted to DB with audit trail.
    Used for quarterly tax filing.
    """
    engine = TaxEngine(db)
    calc = await engine.calculate(
        user_id=current_user.id,
        revenue=data.revenue,
        industry_code=data.industry_code,
        period_year=data.year,
        period_quarter=data.quarter,
    )
    return APIResponse(
        data=TaxCalculationResponse.model_validate(calc),
        message="Tax calculated and saved",
    )


@router.get("/calculations", response_model=APIResponse[list[TaxCalculationResponse]])
async def list_calculations(
    year: Optional[int] = Query(None),
    quarter: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List past tax calculations."""
    stmt = select(TaxCalculation).where(TaxCalculation.user_id == current_user.id)
    if year:
        stmt = stmt.where(TaxCalculation.period_year == year)
    if quarter:
        stmt = stmt.where(TaxCalculation.period_quarter == quarter)
    stmt = stmt.order_by(TaxCalculation.calculated_at.desc())

    result = await db.execute(stmt)
    calcs = list(result.scalars().all())
    return APIResponse(data=[TaxCalculationResponse.model_validate(c) for c in calcs])
