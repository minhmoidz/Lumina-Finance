"""
Tax API — Endpoints cho Tax Engine theo TT 152/2025/TT-BTC.

Endpoints:
  GET  /tax/rules          — Danh sách quy tắc thuế.
  POST /tax/rules          — Tạo quy tắc thuế mới (admin).
  PUT  /tax/rules/{id}     — Cập nhật quy tắc thuế (admin).
  GET  /tax/estimate       — Ước tính thuế realtime (không lưu DB).
  POST /tax/calculate      — Tính thuế chính thức (lưu DB).
  POST /tax/finalize       — Khoá sổ thuế cho kỳ.
  GET  /tax/calculations   — Lịch sử phiếu tính thuế.
  GET  /tax/ledger-type    — Tra cứu mẫu sổ kế toán theo DT.

Cơ sở pháp lý:
  TT 152/2025/TT-BTC, NĐ 68/2025/NĐ-CP.
"""
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.exceptions import NotFoundException
from app.models.user import User
from app.models.tax_rule import TaxRule, IndustryGroup, RevenueLevel
from app.models.tax_calculation import TaxCalculation
from app.schemas.common import APIResponse
from app.schemas.tax import (
    TaxRuleCreate, TaxRuleUpdate, TaxRuleResponse,
    TaxEstimateRequest, TaxFinalizeRequest,
    TaxCalculationResponse,
)
from app.services.tax_engine import TaxEngineService

router = APIRouter(prefix="/tax", tags=["Tax Engine — TT 152/2025"])


# ═══════════════════════════════════════════════════════════════════
#  Tax Rules CRUD
# ═══════════════════════════════════════════════════════════════════

@router.get("/rules", response_model=APIResponse[list[TaxRuleResponse]])
async def list_tax_rules(
    industry_code: Optional[str] = Query(None, description="Lọc theo mã ngành"),
    industry_group: Optional[IndustryGroup] = Query(None, description="Lọc theo nhóm ngành"),
    revenue_level: Optional[int] = Query(None, ge=0, le=3, description="Lọc theo bậc DT (0-3)"),
    active_only: bool = Query(True, description="Chỉ hiển thị rule đang hiệu lực"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Danh sách tất cả quy tắc thuế, có thể lọc theo ngành/bậc.

    Trả về danh sách TaxRule sắp xếp theo effective_date giảm dần.
    """
    stmt = select(TaxRule)
    if industry_code:
        stmt = stmt.where(TaxRule.industry_code == industry_code)
    if industry_group:
        stmt = stmt.where(TaxRule.industry_group == industry_group)
    if revenue_level is not None:
        stmt = stmt.where(TaxRule.revenue_level == RevenueLevel(revenue_level))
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
    """
    Tạo quy tắc thuế mới (admin only trong production).

    Mỗi rule đại diện cho 1 ngành × 1 bậc doanh thu × 1 phương pháp TNCN.
    Ví dụ: "TT152_GOODS_L1_A" = Hàng hoá, Level 1, Phương pháp A.
    """
    rule = TaxRule(
        rule_name=data.rule_name,
        rule_code=data.rule_code,
        industry_code=data.industry_code,
        industry_group=data.industry_group,
        industry_name=data.industry_name,
        revenue_level=data.revenue_level,
        vat_rate=data.vat_rate,
        pit_rate=data.pit_rate,
        pit_profit_rate=data.pit_profit_rate,
        pit_method=data.pit_method,
        exempt_threshold=data.exempt_threshold,
        revenue_threshold_min=data.revenue_threshold_min,
        revenue_threshold_max=data.revenue_threshold_max,
        ledger_template=data.ledger_template,
        effective_date=data.effective_date,
        expiry_date=data.expiry_date,
        legal_reference=data.legal_reference,
        description=data.description,
        version=data.version,
    )
    db.add(rule)
    await db.flush()
    return APIResponse(
        data=TaxRuleResponse.model_validate(rule),
        message="Tạo quy tắc thuế thành công",
    )


@router.put("/rules/{rule_id}", response_model=APIResponse[TaxRuleResponse])
async def update_tax_rule(
    rule_id: str,
    data: TaxRuleUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Cập nhật quy tắc thuế (partial update)."""
    rule = await db.get(TaxRule, rule_id)
    if not rule:
        raise NotFoundException("Tax rule", rule_id)

    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(rule, field, value)

    await db.flush()
    return APIResponse(
        data=TaxRuleResponse.model_validate(rule),
        message="Cập nhật quy tắc thuế thành công",
    )


# ═══════════════════════════════════════════════════════════════════
#  Tax Estimation (GET — không lưu DB)
# ═══════════════════════════════════════════════════════════════════

@router.get("/estimate", response_model=APIResponse[dict])
async def estimate_tax(
    industry_group: IndustryGroup = Query(..., description="Nhóm ngành nghề"),
    year: int = Query(..., ge=2020, le=2100, description="Năm tài chính"),
    quarter: Optional[int] = Query(None, ge=1, le=4, description="Quý (1-4)"),
    month: Optional[int] = Query(None, ge=1, le=12, description="Tháng (1-12)"),
    revenue: Optional[Decimal] = Query(None, ge=0, description="Ghi đè DT (VNĐ)"),
    expense: Optional[Decimal] = Query(None, ge=0, description="Ghi đè CP (VNĐ)"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Ước tính thuế GTGT + TNCN realtime (không lưu vào DB).

    Engine tự động:
    1. Tính DT/CP luỹ kế từ transactions trong DB.
    2. Xác định bậc doanh thu (Level 0-3).
    3. Tính cả 2 phương pháp TNCN (A & B) cho Level 1.
    4. Chọn phương pháp tối ưu (ít thuế nhất).

    Nếu truyền revenue/expense → ghi đè giá trị tự tính (what-if scenario).

    Căn cứ: TT 152/2025/TT-BTC, NĐ 68/2025/NĐ-CP.
    """
    engine = TaxEngineService(db)
    result = await engine.estimate_tax(
        user_id=current_user.id,
        industry_group=industry_group,
        period_year=year,
        period_quarter=quarter,
        period_month=month,
        override_revenue=revenue,
        override_expense=expense,
    )
    return APIResponse(data=result, message="Ước tính thuế theo TT 152/2025")


@router.post("/estimate", response_model=APIResponse[dict])
async def estimate_tax_post(
    data: TaxEstimateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Ước tính thuế (POST) — tương thích ngược với API cũ.

    Nếu industry_group được cung cấp → dùng engine mới (TT 152/2025).
    Nếu chỉ có industry_code → dùng engine legacy.
    """
    engine = TaxEngineService(db)

    if data.industry_group:
        result = await engine.estimate_tax(
            user_id=current_user.id,
            industry_group=data.industry_group,
            period_year=data.year,
            period_quarter=data.quarter,
            period_month=data.month,
            override_revenue=data.revenue,
            override_expense=data.expense,
        )
    else:
        # Legacy fallback
        result = await engine.estimate(
            revenue=data.revenue or Decimal("0"),
            industry_code=data.industry_code,
        )

    return APIResponse(data=result, message="Ước tính thuế thành công")


# ═══════════════════════════════════════════════════════════════════
#  Tax Calculation (POST — lưu DB)
# ═══════════════════════════════════════════════════════════════════

@router.post("/calculate", response_model=APIResponse[TaxCalculationResponse])
async def calculate_tax(
    data: TaxEstimateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Tính thuế chính thức — lưu phiếu DRAFT vào DB với audit trail.

    Sau khi tính xong, dùng POST /tax/finalize để khoá sổ.
    """
    engine = TaxEngineService(db)

    if data.industry_group:
        calc = await engine.calculate_tax_liability(
            user_id=current_user.id,
            industry_group=data.industry_group,
            period_year=data.year,
            period_quarter=data.quarter,
            period_month=data.month,
            override_revenue=data.revenue,
            override_expense=data.expense,
            persist=True,
        )
    else:
        # Legacy fallback
        calc = await engine.calculate(
            user_id=current_user.id,
            revenue=data.revenue or Decimal("0"),
            industry_code=data.industry_code,
            period_year=data.year,
            period_quarter=data.quarter,
        )

    return APIResponse(
        data=TaxCalculationResponse.model_validate(calc),
        message="Tính thuế thành công — phiếu DRAFT đã tạo",
    )


# ═══════════════════════════════════════════════════════════════════
#  Finalize Period (POST — khoá sổ)
# ═══════════════════════════════════════════════════════════════════

@router.post("/finalize", response_model=APIResponse[TaxCalculationResponse])
async def finalize_tax(
    data: TaxFinalizeRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Khoá sổ thuế cho kỳ (tháng/quý).

    Sau khi khoá:
    - Không cho chỉnh sửa phiếu tính thuế.
    - Có thể dùng chức năng điều chỉnh (amend) nếu cần.

    Căn cứ: TT 152/2025/TT-BTC, Điều 15 — Kỳ hạn nộp thuế.
    """
    engine = TaxEngineService(db)
    calc = await engine.finalize_period(
        user_id=current_user.id,
        industry_group=data.industry_group,
        period_year=data.year,
        period_quarter=data.quarter,
        period_month=data.month,
    )
    return APIResponse(
        data=TaxCalculationResponse.model_validate(calc),
        message=(
            f"Khoá sổ thuế kỳ {data.year}"
            + (f"/Q{data.quarter}" if data.quarter else "")
            + " thành công"
        ),
    )


# ═══════════════════════════════════════════════════════════════════
#  Tax Calculation History (GET)
# ═══════════════════════════════════════════════════════════════════

@router.get("/calculations", response_model=APIResponse[list[TaxCalculationResponse]])
async def list_calculations(
    year: Optional[int] = Query(None, description="Lọc theo năm"),
    quarter: Optional[int] = Query(None, ge=1, le=4, description="Lọc theo quý"),
    status: Optional[str] = Query(None, description="Lọc theo trạng thái (draft/finalized)"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Lịch sử phiếu tính thuế của user."""
    stmt = select(TaxCalculation).where(TaxCalculation.user_id == current_user.id)
    if year:
        stmt = stmt.where(TaxCalculation.period_year == year)
    if quarter:
        stmt = stmt.where(TaxCalculation.period_quarter == quarter)
    if status:
        stmt = stmt.where(TaxCalculation.status == status)
    stmt = stmt.order_by(TaxCalculation.calculated_at.desc())

    result = await db.execute(stmt)
    calcs = list(result.scalars().all())
    return APIResponse(data=[TaxCalculationResponse.model_validate(c) for c in calcs])


# ═══════════════════════════════════════════════════════════════════
#  Ledger Type Lookup (GET)
# ═══════════════════════════════════════════════════════════════════

@router.get("/ledger-type", response_model=APIResponse[dict])
async def get_ledger_type(
    revenue: Decimal = Query(..., ge=0, description="Doanh thu năm (VNĐ)"),
    pit_method: Optional[str] = Query(None, description="Phương pháp TNCN (rate_on_revenue / profit_based)"),
    current_user: User = Depends(get_current_user),
):
    """
    Tra cứu mẫu sổ kế toán theo doanh thu năm.

    Trả về mẫu sổ phù hợp (S1a-HKD, S2a-HKD, S2b-HKD)
    dựa trên bậc doanh thu theo TT 152/2025/TT-BTC, Phụ lục II.
    """
    from app.models.tax_rule import PITMethod as PM

    method = PM.EXEMPT
    if pit_method == "rate_on_revenue":
        method = PM.RATE_ON_REVENUE
    elif pit_method == "profit_based":
        method = PM.PROFIT_BASED

    level = TaxEngineService.determine_revenue_level(revenue)
    ledger = TaxEngineService.get_required_ledger(revenue, method)

    level_labels = {
        RevenueLevel.LEVEL_0: "Miễn thuế (DT ≤ 500M)",
        RevenueLevel.LEVEL_1: "Bậc 1 (500M < DT ≤ 3 tỷ)",
        RevenueLevel.LEVEL_2: "Bậc 2 (3 tỷ < DT ≤ 50 tỷ)",
        RevenueLevel.LEVEL_3: "Bậc 3 (DT > 50 tỷ)",
    }

    return APIResponse(
        data={
            "revenue": str(revenue),
            "revenue_level": level.value,
            "level_label": level_labels.get(level, ""),
            "ledger_template": ledger,
            "pit_method": method.value,
        },
        message="Tra cứu mẫu sổ thành công",
    )
