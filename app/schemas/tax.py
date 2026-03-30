"""
Tax Schemas — Tax rules, calculations, and summaries
"""
from pydantic import BaseModel, Field
from typing import Optional
from datetime import date


class TaxRuleResponse(BaseModel):
    id: str
    rule_name: str
    rule_code: str
    industry_code: str
    industry_name: str
    vat_rate: float
    pit_rate: float
    revenue_threshold: float
    effective_date: str
    expiry_date: Optional[str]
    legal_reference: Optional[str]
    is_active: bool

    model_config = {"from_attributes": True}


class TaxRuleCreate(BaseModel):
    rule_name: str = Field(..., examples=["HKD Dịch vụ ăn uống"])
    rule_code: str = Field(..., examples=["HKD_FOOD_56"])
    industry_code: str = Field(..., examples=["56"])
    industry_name: str = Field(..., examples=["Dịch vụ ăn uống"])
    vat_rate: float = Field(..., ge=0, le=1, examples=[0.01])
    pit_rate: float = Field(..., ge=0, le=1, examples=[0.005])
    revenue_threshold: float = Field(100_000_000, examples=[100000000])
    effective_date: date
    expiry_date: Optional[date] = None
    legal_reference: Optional[str] = Field(None, examples=["Thông tư 40/2021/TT-BTC"])
    description: Optional[str] = None


class TaxRuleUpdate(BaseModel):
    vat_rate: Optional[float] = Field(None, ge=0, le=1)
    pit_rate: Optional[float] = Field(None, ge=0, le=1)
    revenue_threshold: Optional[float] = None
    expiry_date: Optional[date] = None
    is_active: Optional[bool] = None
    legal_reference: Optional[str] = None


class TaxCalculationResponse(BaseModel):
    id: str
    revenue: float
    expense: float
    vat_amount: float
    pit_amount: float
    total_tax: float
    vat_rate_applied: float
    pit_rate_applied: float
    period_year: Optional[int]
    period_quarter: Optional[int]
    calculated_at: str
    tax_rule: Optional[TaxRuleResponse]

    model_config = {"from_attributes": True}


class TaxEstimateRequest(BaseModel):
    """Manual tax estimation input."""
    revenue: float = Field(..., ge=0, examples=[85000000])
    industry_code: str = Field(..., examples=["56"])
    year: int = Field(..., examples=[2024])
    quarter: Optional[int] = Field(None, ge=1, le=4)


class TaxSummaryResponse(BaseModel):
    """Dashboard tax summary — maps to Flutter DashboardScreen hero card."""
    annual_revenue: float
    annual_expense: float
    annual_profit: float
    tax_threshold: float
    threshold_progress: float  # 0.0 → 1.0
    remaining_to_threshold: float
    is_above_threshold: bool
    estimated_vat: float
    estimated_pit: float
    total_estimated_tax: float
    days_until_deadline: int
    current_quarter: str
    vat_rate: float
    pit_rate: float
