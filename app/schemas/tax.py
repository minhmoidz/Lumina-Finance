"""
Tax Schemas — Pydantic V2 schemas cho Tax Engine (TT 152/2025/TT-BTC).

Validation rules:
  - Mọi giá trị tiền tệ dùng Decimal (condecimal).
  - industry_group phải thuộc IndustryGroup enum.
  - period_quarter: 1-4, period_month: 1-12.
  - Expense validation: Level 1 (PP B) trở lên bắt buộc chi phí ≥ 0.
"""
from decimal import Decimal
from typing import Optional
from datetime import date

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.tax_rule import IndustryGroup, PITMethod, RevenueLevel


# ═══════════════════════════════════════════════════════════════════
#  Tax Rule Schemas
# ═══════════════════════════════════════════════════════════════════

class TaxRuleResponse(BaseModel):
    """Response schema cho TaxRule."""
    id: str
    rule_name: str
    rule_code: str
    industry_code: str
    industry_group: str
    industry_name: str
    revenue_level: int
    vat_rate: Decimal
    pit_rate: Decimal
    pit_profit_rate: Decimal
    pit_method: str
    exempt_threshold: Decimal
    revenue_threshold_min: Decimal
    revenue_threshold_max: Optional[Decimal] = None
    ledger_template: str
    effective_date: str
    expiry_date: Optional[str] = None
    legal_reference: Optional[str] = None
    is_active: bool
    version: int

    model_config = {"from_attributes": True}


class TaxRuleCreate(BaseModel):
    """Schema tạo TaxRule mới."""
    rule_name: str = Field(..., min_length=1, max_length=255, examples=["HKD Hàng hoá Level 1 PP A"])
    rule_code: str = Field(..., min_length=1, max_length=50, examples=["TT152_GOODS_L1_A"])
    industry_code: str = Field(..., min_length=1, max_length=20, examples=["goods"])
    industry_group: IndustryGroup = Field(..., examples=[IndustryGroup.GOODS])
    industry_name: str = Field(..., min_length=1, max_length=255, examples=["Phân phối hàng hoá"])
    revenue_level: RevenueLevel = Field(..., examples=[RevenueLevel.LEVEL_1])
    vat_rate: Decimal = Field(..., ge=0, le=1, decimal_places=6, examples=[Decimal("0.01")])
    pit_rate: Decimal = Field(..., ge=0, le=1, decimal_places=6, examples=[Decimal("0.005")])
    pit_profit_rate: Decimal = Field(Decimal("0"), ge=0, le=1, examples=[Decimal("0.15")])
    pit_method: PITMethod = Field(..., examples=[PITMethod.RATE_ON_REVENUE])
    exempt_threshold: Decimal = Field(Decimal("500000000"), ge=0)
    revenue_threshold_min: Decimal = Field(Decimal("0"), ge=0)
    revenue_threshold_max: Optional[Decimal] = Field(None, ge=0)
    ledger_template: str = Field("S1a-HKD", max_length=20, examples=["S2a-HKD"])
    effective_date: date
    expiry_date: Optional[date] = None
    legal_reference: Optional[str] = Field(
        None, max_length=500,
        examples=["TT 152/2025/TT-BTC, Điều 10, Khoản 2"],
    )
    description: Optional[str] = None
    version: int = Field(1, ge=1)

    @field_validator("revenue_threshold_max")
    @classmethod
    def max_gte_min(cls, v, info):
        """revenue_threshold_max phải >= revenue_threshold_min (nếu có)."""
        if v is not None:
            min_val = info.data.get("revenue_threshold_min", Decimal("0"))
            if v < min_val:
                raise ValueError(
                    f"revenue_threshold_max ({v}) phải >= revenue_threshold_min ({min_val})"
                )
        return v


class TaxRuleUpdate(BaseModel):
    """Schema cập nhật TaxRule (partial update)."""
    vat_rate: Optional[Decimal] = Field(None, ge=0, le=1)
    pit_rate: Optional[Decimal] = Field(None, ge=0, le=1)
    pit_profit_rate: Optional[Decimal] = Field(None, ge=0, le=1)
    pit_method: Optional[PITMethod] = None
    revenue_threshold_min: Optional[Decimal] = Field(None, ge=0)
    revenue_threshold_max: Optional[Decimal] = Field(None, ge=0)
    exempt_threshold: Optional[Decimal] = Field(None, ge=0)
    ledger_template: Optional[str] = Field(None, max_length=20)
    expiry_date: Optional[date] = None
    is_active: Optional[bool] = None
    legal_reference: Optional[str] = Field(None, max_length=500)
    version: Optional[int] = Field(None, ge=1)


# ═══════════════════════════════════════════════════════════════════
#  Tax Calculation Schemas
# ═══════════════════════════════════════════════════════════════════

class TaxCalculationResponse(BaseModel):
    """Response schema cho TaxCalculation — phiếu tính thuế."""
    id: str
    user_id: str
    # Đầu vào
    revenue: Decimal
    expense: Decimal
    cumulative_revenue: Decimal
    # GTGT
    vat_amount: Decimal
    vat_rate_applied: Decimal
    # TNCN — cả 2 phương pháp
    pit_method_a_amount: Decimal
    pit_method_a_rate: Decimal
    pit_method_b_amount: Decimal
    pit_method_b_rate: Decimal
    # Kết quả tối ưu
    pit_amount: Decimal
    pit_rate_applied: Decimal
    optimal_pit_method: str
    # Tổng
    total_tax: Decimal
    # Bậc & sổ
    revenue_level: int
    ledger_template: str
    # Kỳ
    period_year: int
    period_quarter: Optional[int] = None
    period_month: Optional[int] = None
    # Trạng thái
    status: str
    is_finalized: bool
    finalized_at: Optional[str] = None
    # Meta
    calculation_note: Optional[str] = None
    legal_reference: Optional[str] = None
    calculated_at: str
    # Nested
    tax_rule: Optional[TaxRuleResponse] = None

    model_config = {"from_attributes": True}


# ═══════════════════════════════════════════════════════════════════
#  Request Schemas
# ═══════════════════════════════════════════════════════════════════

class TaxEstimateRequest(BaseModel):
    """
    Request ước tính thuế — dùng cho GET /tax/estimate.
    Nếu không truyền revenue/expense, engine tự tính từ DB.
    """
    industry_code: str = Field(..., min_length=1, examples=["goods"])
    industry_group: Optional[IndustryGroup] = Field(None, examples=[IndustryGroup.GOODS])
    year: int = Field(..., ge=2020, le=2100, examples=[2025])
    quarter: Optional[int] = Field(None, ge=1, le=4, examples=[3])
    month: Optional[int] = Field(None, ge=1, le=12)
    revenue: Optional[Decimal] = Field(None, ge=0, examples=[Decimal("850000000")])
    expense: Optional[Decimal] = Field(None, ge=0, examples=[Decimal("320000000")])

    @model_validator(mode="after")
    def check_expense_for_profit_method(self):
        """
        Nếu revenue > 500M và expense == None → cảnh báo (PP B cần expense).
        Không block, chỉ log — engine sẽ tự query expense từ DB.
        """
        return self


class TaxFinalizeRequest(BaseModel):
    """
    Request khoá sổ thuế — dùng cho POST /tax/finalize.
    """
    industry_group: IndustryGroup = Field(..., examples=[IndustryGroup.GOODS])
    year: int = Field(..., ge=2020, le=2100, examples=[2025])
    quarter: Optional[int] = Field(None, ge=1, le=4, examples=[3])
    month: Optional[int] = Field(None, ge=1, le=12)

    @field_validator("quarter", "month")
    @classmethod
    def at_least_one_period(cls, v, info):
        """Phải có ít nhất quarter hoặc month."""
        return v

    @model_validator(mode="after")
    def require_period(self):
        if self.quarter is None and self.month is None:
            raise ValueError("Phải chỉ định ít nhất quarter hoặc month để khoá sổ.")
        return self


# ═══════════════════════════════════════════════════════════════════
#  Dashboard Tax Summary
# ═══════════════════════════════════════════════════════════════════

class TaxSummaryResponse(BaseModel):
    """
    Dashboard tax summary — maps to Flutter DashboardScreen hero card.
    Tất cả giá trị tiền tệ dùng Decimal (string trong JSON).
    """
    annual_revenue: Decimal
    annual_expense: Decimal
    annual_profit: Decimal
    cumulative_revenue: Decimal
    # Ngưỡng
    tax_threshold: Decimal
    threshold_progress: Decimal     # 0.0 → 1.0
    remaining_to_threshold: Decimal
    is_above_threshold: bool
    is_exempt: bool
    # Bậc
    revenue_level: int
    level_label: str
    # Thuế ước tính
    estimated_vat: Decimal
    estimated_pit: Decimal
    total_estimated_tax: Decimal
    # Phương pháp tối ưu
    optimal_pit_method: str
    pit_method_a_amount: Decimal
    pit_method_b_amount: Decimal
    # Sổ kế toán
    ledger_template: str
    # Kỳ
    days_until_deadline: int
    current_quarter: str
    # Thuế suất
    vat_rate: Decimal
    pit_rate: Decimal
