"""
TaxEngineService — Bộ máy tính thuế hiệu suất cao theo TT 152/2025/TT-BTC.

Cơ sở pháp lý:
  ┌─────────────────────────────────────────────────────────────────────┐
  │ Thông tư 152/2025/TT-BTC — Hướng dẫn thuế GTGT, TNCN cho HKD     │
  │ Nghị định 68/2025/NĐ-CP  — Ngưỡng doanh thu 500 triệu VNĐ/năm   │
  └─────────────────────────────────────────────────────────────────────┘

Bậc doanh thu (Revenue Level):
  Level 0: DT ≤ 500M      → Miễn thuế GTGT và TNCN.       Sổ S1a-HKD.
  Level 1: 500M < DT ≤ 3B → GTGT = DT × thuế suất ngành.
           TNCN (chọn tối ưu):
             Phương pháp A: (DT − 500M) × tỷ lệ % ngành.
             Phương pháp B: (DT − CP hợp lệ) × 15%.
           Sổ S2a-HKD (PP A) hoặc S2b-HKD (PP B).
  Level 2: 3B < DT ≤ 50B  → TNCN = (DT − CP) × 17%.      Sổ S2b-HKD.
  Level 3: DT > 50B       → TNCN = (DT − CP) × 20%.       Sổ S2b-HKD.

Thuế suất ngành (Phụ lục I TT 152/2025):
  ┌──────────────────────────────────────────┬────────┬──────────┐
  │ Ngành                                    │ GTGT % │ TNCN %   │
  ├──────────────────────────────────────────┼────────┼──────────┤
  │ Phân phối hàng hoá (goods)               │   1%   │   0.5%   │
  │ DV, XD không bao thầu NVL (services)     │   5%   │   2.0%   │
  │ SX, VT, XD có bao thầu NVL (manufact.)   │   3%   │   1.5%   │
  │ Hoạt động khác (other)                   │   2%   │   1.0%   │
  │ Cho thuê bất động sản (real_estate)      │   5%   │   5.0%   │
  └──────────────────────────────────────────┴────────┴──────────┘

Nguyên tắc kỹ thuật:
  - MỌI phép toán tiền tệ dùng Decimal — TUYỆT ĐỐI KHÔNG dùng float.
  - Kết quả luôn round 2 decimal places (đơn vị VNĐ).
  - Service nhận AsyncSession qua DI, flush KHÔNG commit (để middleware commit).
"""
import json
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from sqlalchemy import select, and_, func
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger

from app.models.tax_rule import TaxRule, IndustryGroup, PITMethod, RevenueLevel
from app.models.tax_calculation import TaxCalculation, CalculationStatus
from app.models.transaction import Transaction, TransactionType
from app.models.audit_log import AuditLog
from app.core.exceptions import TaxRuleNotFoundException, BadRequestException


# ═══════════════════════════════════════════════════════════════════
#  Hàm tiện ích Decimal
# ═══════════════════════════════════════════════════════════════════

def _d(value) -> Decimal:
    """Chuyển đổi giá trị bất kì sang Decimal, an toàn."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        return Decimal(str(value))
    return Decimal(value)


def _round_vnd(value: Decimal) -> Decimal:
    """Làm tròn số tiền VNĐ — 2 chữ số thập phân (đồng)."""
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


# ═══════════════════════════════════════════════════════════════════
#  Hằng số ngưỡng doanh thu (lấy từ NĐ 68/2025 & TT 152/2025)
# ═══════════════════════════════════════════════════════════════════

THRESHOLD_EXEMPT = Decimal("500000000")       # 500 triệu VNĐ/năm
THRESHOLD_LEVEL_1_MAX = Decimal("3000000000")  # 3 tỷ VNĐ/năm
THRESHOLD_LEVEL_2_MAX = Decimal("50000000000") # 50 tỷ VNĐ/năm

# Thuế suất TNCN trên lợi nhuận theo bậc
PIT_PROFIT_RATES = {
    RevenueLevel.LEVEL_0: Decimal("0"),
    RevenueLevel.LEVEL_1: Decimal("0.15"),     # 15%
    RevenueLevel.LEVEL_2: Decimal("0.17"),     # 17%
    RevenueLevel.LEVEL_3: Decimal("0.20"),     # 20%
}


# ═══════════════════════════════════════════════════════════════════
#  TaxEngineService
# ═══════════════════════════════════════════════════════════════════

class TaxEngineService:
    """
    Bộ máy tính thuế chính — theo TT 152/2025/TT-BTC.

    Usage:
        engine = TaxEngineService(db_session)

        # Ước tính nhanh (không lưu DB):
        result = await engine.estimate_tax(user_id, period_year=2025, period_quarter=3)

        # Tính chính thức + lưu DB:
        calc = await engine.calculate_tax_liability(user_id, period_year=2025, period_quarter=3)

        # Khoá sổ:
        calc = await engine.finalize_period(user_id, period_year=2025, period_quarter=3)
    """

    def __init__(self, db: AsyncSession):
        self.db = db

    # ─── 1. Xác định bậc doanh thu ──────────────────────────────

    @staticmethod
    def determine_revenue_level(annual_revenue: Decimal) -> RevenueLevel:
        """
        Xác định bậc doanh thu (Level 0–3) từ tổng DT năm.

        Căn cứ:
          NĐ 68/2025/NĐ-CP, Điều 4; TT 152/2025/TT-BTC, Điều 7.
        """
        if annual_revenue <= THRESHOLD_EXEMPT:
            return RevenueLevel.LEVEL_0
        elif annual_revenue <= THRESHOLD_LEVEL_1_MAX:
            return RevenueLevel.LEVEL_1
        elif annual_revenue <= THRESHOLD_LEVEL_2_MAX:
            return RevenueLevel.LEVEL_2
        else:
            return RevenueLevel.LEVEL_3

    # ─── 2. Xác định mẫu sổ kế toán ────────────────────────────

    @staticmethod
    def get_required_ledger(
        annual_revenue: Decimal,
        pit_method: PITMethod = PITMethod.EXEMPT,
    ) -> str:
        """
        Trả về mẫu sổ kế toán đúng theo TT 152/2025/TT-BTC, Phụ lục II.

        ┌──────────┬────────────┬──────────────────────────────────────┐
        │ Bậc      │ Mẫu sổ    │ Ghi chú                              │
        ├──────────┼────────────┼──────────────────────────────────────┤
        │ Level 0  │ S1a-HKD   │ Sổ ghi chép đơn giản (miễn thuế)    │
        │ Level 1A │ S2a-HKD   │ Sổ thuế theo phương pháp A           │
        │ Level 1B │ S2b-HKD   │ Sổ thuế theo phương pháp B           │
        │ Level 2  │ S2b-HKD   │ Bắt buộc PP B (theo lợi nhuận)       │
        │ Level 3  │ S2b-HKD   │ Bắt buộc PP B (theo lợi nhuận)       │
        └──────────┴────────────┴──────────────────────────────────────┘
        """
        level = TaxEngineService.determine_revenue_level(annual_revenue)
        if level == RevenueLevel.LEVEL_0:
            return "S1a-HKD"
        if level == RevenueLevel.LEVEL_1:
            if pit_method == PITMethod.RATE_ON_REVENUE:
                return "S2a-HKD"
            return "S2b-HKD"
        # Level 2 & 3 → bắt buộc PP B
        return "S2b-HKD"

    # ─── 3. Tra cứu TaxRule từ DB ──────────────────────────────

    async def _get_applicable_rule(
        self,
        industry_group: IndustryGroup,
        revenue_level: RevenueLevel,
        pit_method: PITMethod,
        calc_date: date,
    ) -> TaxRule:
        """
        Tìm TaxRule phù hợp nhất cho ngành × bậc × phương pháp, có hiệu lực
        tại calc_date. Rule mới nhất (effective_date DESC) được ưu tiên.

        Raises TaxRuleNotFoundException nếu không tìm thấy.
        """
        stmt = (
            select(TaxRule)
            .where(
                and_(
                    TaxRule.industry_group == industry_group,
                    TaxRule.revenue_level == revenue_level,
                    TaxRule.pit_method == pit_method,
                    TaxRule.is_active == True,  # noqa: E712
                    TaxRule.effective_date <= calc_date,
                )
            )
            .where(
                (TaxRule.expiry_date == None) | (TaxRule.expiry_date >= calc_date)  # noqa: E711
            )
            .order_by(TaxRule.effective_date.desc())
            .limit(1)
        )

        result = await self.db.execute(stmt)
        rule = result.scalar_one_or_none()

        if rule is None:
            logger.error(
                f"Không tìm thấy TaxRule: group={industry_group.value}, "
                f"level={revenue_level.value}, method={pit_method.value}, "
                f"date={calc_date}"
            )
            raise TaxRuleNotFoundException(
                f"{industry_group.value}/L{revenue_level.value}/{pit_method.value}"
            )

        logger.debug(
            f"TaxRule resolved: {rule.rule_code} "
            f"(VAT={rule.vat_rate}, PIT={rule.pit_rate}, PIT_profit={rule.pit_profit_rate})"
        )
        return rule

    # ─── Helper: Fallback tra cứu theo industry_code (backward compat) ──

    async def _get_rule_by_industry_code(
        self,
        industry_code: str,
        calc_date: date,
    ) -> TaxRule:
        """
        Fallback: tra cứu TaxRule theo industry_code cũ (tương thích ngược).
        Dùng khi chưa có industry_group mapping.
        """
        stmt = (
            select(TaxRule)
            .where(
                and_(
                    TaxRule.industry_code == industry_code,
                    TaxRule.is_active == True,  # noqa: E712
                    TaxRule.effective_date <= calc_date,
                )
            )
            .where(
                (TaxRule.expiry_date == None) | (TaxRule.expiry_date >= calc_date)  # noqa: E711
            )
            .order_by(TaxRule.effective_date.desc())
            .limit(1)
        )
        result = await self.db.execute(stmt)
        rule = result.scalar_one_or_none()

        if rule is None:
            raise TaxRuleNotFoundException(industry_code)
        return rule

    # ─── 4. Tính doanh thu luỹ kế trong năm ─────────────────────

    async def _get_cumulative_revenue(
        self,
        user_id: str,
        year: int,
        up_to_month: Optional[int] = None,
    ) -> Decimal:
        """
        Truy vấn tổng doanh thu (income) luỹ kế của user trong năm.
        Dùng để xác định bậc doanh thu hiện tại.
        """
        stmt = (
            select(func.coalesce(func.sum(Transaction.amount), 0))
            .where(
                and_(
                    Transaction.user_id == user_id,
                    Transaction.type == TransactionType.INCOME,
                    func.extract("year", Transaction.transaction_date) == year,
                )
            )
        )
        if up_to_month:
            stmt = stmt.where(
                func.extract("month", Transaction.transaction_date) <= up_to_month,
            )

        result = await self.db.execute(stmt)
        total = result.scalar_one_or_none() or 0
        return _d(total)

    # ─── 5. Tính tổng chi phí hợp lệ (expense) ─────────────────

    async def _get_total_expense(
        self,
        user_id: str,
        year: int,
        up_to_month: Optional[int] = None,
    ) -> Decimal:
        """
        Truy vấn tổng chi phí hợp lệ của user trong năm.
        Chỉ tính giao dịch đã confirmed/booked.
        """
        from app.models.transaction import TransactionStatus

        stmt = (
            select(func.coalesce(func.sum(Transaction.amount), 0))
            .where(
                and_(
                    Transaction.user_id == user_id,
                    Transaction.type == TransactionType.EXPENSE,
                    func.extract("year", Transaction.transaction_date) == year,
                    Transaction.status.in_([
                        TransactionStatus.CONFIRMED,
                        TransactionStatus.BOOKED,
                    ]),
                )
            )
        )
        if up_to_month:
            stmt = stmt.where(
                func.extract("month", Transaction.transaction_date) <= up_to_month,
            )

        result = await self.db.execute(stmt)
        total = result.scalar_one_or_none() or 0
        return _d(total)

    # ═══════════════════════════════════════════════════════════════
    #  CORE: Tính thuế đầy đủ
    # ═══════════════════════════════════════════════════════════════

    async def calculate_tax_liability(
        self,
        user_id: str,
        industry_group: IndustryGroup,
        period_year: int,
        period_quarter: Optional[int] = None,
        period_month: Optional[int] = None,
        override_revenue: Optional[Decimal] = None,
        override_expense: Optional[Decimal] = None,
        transaction_id: Optional[str] = None,
        persist: bool = True,
    ) -> TaxCalculation:
        """
        Tính nghĩa vụ thuế GTGT + TNCN cho user trong kỳ.

        Quy trình (theo TT 152/2025/TT-BTC):
        ───────────────────────────────────────
        1. Tính tổng DT luỹ kế năm → xác định RevenueLevel.
        2. Level 0 → miễn thuế, return.
        3. Level 1 → tính CẢ HAI phương pháp A và B:
           A: TNCN = (DT − 500M) × pit_rate ngành.
           B: TNCN = (DT − CP hợp lệ) × 15%.
           → Chọn phương pháp ít thuế hơn.
        4. Level 2 → TNCN = (DT − CP) × 17%.
        5. Level 3 → TNCN = (DT − CP) × 20%.
        6. GTGT = DT × vat_rate ngành (Level 1-3, dùng rule Level 1).
        7. Lưu TaxCalculation vào DB (nếu persist=True).

        Args:
            user_id:          UUID người dùng.
            industry_group:   Nhóm ngành nghề (IndustryGroup enum).
            period_year:      Năm tài chính (e.g. 2025).
            period_quarter:   Quý (1-4), optional.
            period_month:     Tháng (1-12), optional.
            override_revenue: Ghi đè DT (dùng cho ước tính what-if).
            override_expense: Ghi đè CP (dùng cho ước tính what-if).
            transaction_id:   FK transaction nếu tính cho 1 GD cụ thể.
            persist:          True = lưu DB; False = chỉ trả dict (estimate).

        Returns:
            TaxCalculation object (đã flush nếu persist=True).

        Raises:
            TaxRuleNotFoundException: Nếu không tìm thấy TaxRule phù hợp.
        """
        calc_date = date.today()

        # ── Bước 1: Tính doanh thu và chi phí luỹ kế ────────────
        up_to_month = period_month or (period_quarter * 3 if period_quarter else 12)

        if override_revenue is not None:
            annual_revenue = _d(override_revenue)
        else:
            annual_revenue = await self._get_cumulative_revenue(
                user_id, period_year, up_to_month,
            )

        if override_expense is not None:
            annual_expense = _d(override_expense)
        else:
            annual_expense = await self._get_total_expense(
                user_id, period_year, up_to_month,
            )

        # ── Bước 2: Xác định bậc ────────────────────────────────
        level = self.determine_revenue_level(annual_revenue)

        logger.info(
            f"[TaxEngine] user={user_id}, year={period_year}, "
            f"revenue={annual_revenue:,.0f}, expense={annual_expense:,.0f}, "
            f"level={level.value}"
        )

        # ── Bước 3-5: Tính thuế theo bậc ────────────────────────
        vat_amount = Decimal("0")
        pit_method_a_amount = Decimal("0")
        pit_method_a_rate = Decimal("0")
        pit_method_b_amount = Decimal("0")
        pit_method_b_rate = Decimal("0")
        pit_amount = Decimal("0")
        pit_rate_applied = Decimal("0")
        optimal_method = PITMethod.EXEMPT
        vat_rate = Decimal("0")
        rule_id = None
        legal_ref = ""

        if level == RevenueLevel.LEVEL_0:
            # ── Miễn thuế ────────────────────────────────────────
            # Chỉ cần tìm rule L0 để có reference
            try:
                rule = await self._get_applicable_rule(
                    industry_group, RevenueLevel.LEVEL_0, PITMethod.EXEMPT, calc_date,
                )
                rule_id = rule.id
                legal_ref = rule.legal_reference or ""
            except Exception:
                # Nếu chưa seed rule L0, tạo fallback
                rule_id = None
                legal_ref = "NĐ 68/2025/NĐ-CP, Điều 4 — Miễn thuế DT ≤ 500M"

            logger.info(f"[TaxEngine] Level 0 — Miễn thuế GTGT + TNCN")

        elif level == RevenueLevel.LEVEL_1:
            # ── Level 1: Tính cả 2 phương pháp, chọn tối ưu ────
            # 1a) Tìm rule phương pháp A
            rule_a = await self._get_applicable_rule(
                industry_group, RevenueLevel.LEVEL_1,
                PITMethod.RATE_ON_REVENUE, calc_date,
            )
            # VAT từ rule A (hoặc rule B — cùng ngành, cùng VAT)
            vat_rate = _d(rule_a.vat_rate)
            vat_amount = _round_vnd(annual_revenue * vat_rate)

            # TNCN phương pháp A: (DT − 500M) × tỷ lệ ngành
            taxable_revenue_a = max(annual_revenue - THRESHOLD_EXEMPT, Decimal("0"))
            pit_method_a_rate = _d(rule_a.pit_rate)
            pit_method_a_amount = _round_vnd(taxable_revenue_a * pit_method_a_rate)

            # 1b) Tìm rule phương pháp B
            rule_b = await self._get_applicable_rule(
                industry_group, RevenueLevel.LEVEL_1,
                PITMethod.PROFIT_BASED, calc_date,
            )
            # TNCN phương pháp B: (DT − CP) × 15%
            taxable_profit_b = max(annual_revenue - annual_expense, Decimal("0"))
            pit_method_b_rate = _d(rule_b.pit_profit_rate)
            pit_method_b_amount = _round_vnd(taxable_profit_b * pit_method_b_rate)

            # 1c) Chọn phương pháp tối ưu (ít thuế hơn)
            if pit_method_a_amount <= pit_method_b_amount:
                pit_amount = pit_method_a_amount
                pit_rate_applied = pit_method_a_rate
                optimal_method = PITMethod.RATE_ON_REVENUE
                rule_id = rule_a.id
                legal_ref = rule_a.legal_reference or ""
            else:
                pit_amount = pit_method_b_amount
                pit_rate_applied = pit_method_b_rate
                optimal_method = PITMethod.PROFIT_BASED
                rule_id = rule_b.id
                legal_ref = rule_b.legal_reference or ""

            logger.info(
                f"[TaxEngine] Level 1 — PP A={pit_method_a_amount:,.0f}, "
                f"PP B={pit_method_b_amount:,.0f}, chọn {optimal_method.value}"
            )

        elif level in (RevenueLevel.LEVEL_2, RevenueLevel.LEVEL_3):
            # ── Level 2/3: Bắt buộc PP B, thuế suất khác nhau ──
            rule = await self._get_applicable_rule(
                industry_group, level, PITMethod.PROFIT_BASED, calc_date,
            )
            rule_id = rule.id
            legal_ref = rule.legal_reference or ""

            # VAT
            vat_rate = _d(rule.vat_rate)
            vat_amount = _round_vnd(annual_revenue * vat_rate)

            # TNCN = (DT − CP) × 17% hoặc 20%
            taxable_profit = max(annual_revenue - annual_expense, Decimal("0"))
            pit_method_b_rate = _d(rule.pit_profit_rate)
            pit_method_b_amount = _round_vnd(taxable_profit * pit_method_b_rate)

            pit_amount = pit_method_b_amount
            pit_rate_applied = pit_method_b_rate
            optimal_method = PITMethod.PROFIT_BASED

            logger.info(
                f"[TaxEngine] Level {level.value} — "
                f"TNCN (PP B) = {pit_amount:,.0f} ({pit_method_b_rate*100}%)"
            )

        # ── Bước 6: Tổng hợp ────────────────────────────────────
        total_tax = _round_vnd(vat_amount + pit_amount)
        ledger = self.get_required_ledger(annual_revenue, optimal_method)

        # ── Bước 7: Tạo TaxCalculation ──────────────────────────
        # Nếu chưa có rule (Level 0 fallback), dùng rule_id nullable
        if rule_id is None:
            # Tạo 1 dummy lookup cho Level 0 fallback
            try:
                fallback_rule = await self._get_rule_by_industry_code(
                    industry_group.value, calc_date,
                )
                rule_id = fallback_rule.id
            except Exception:
                # Nếu thật sự chưa seed, raise lỗi rõ ràng
                raise BadRequestException(
                    f"Chưa có bảng thuế suất cho ngành {industry_group.value}. "
                    f"Vui lòng liên hệ admin để cập nhật."
                )

        calculation = TaxCalculation(
            user_id=user_id,
            transaction_id=transaction_id,
            tax_rule_id=rule_id,
            # Đầu vào
            revenue=annual_revenue,
            expense=annual_expense,
            cumulative_revenue=annual_revenue,
            # GTGT
            vat_amount=vat_amount,
            vat_rate_applied=vat_rate,
            # TNCN — PP A
            pit_method_a_amount=pit_method_a_amount,
            pit_method_a_rate=pit_method_a_rate,
            # TNCN — PP B
            pit_method_b_amount=pit_method_b_amount,
            pit_method_b_rate=pit_method_b_rate,
            # TNCN — Kết quả tối ưu
            pit_amount=pit_amount,
            pit_rate_applied=pit_rate_applied,
            optimal_pit_method=optimal_method,
            # Tổng
            total_tax=total_tax,
            revenue_level=level,
            ledger_template=ledger,
            # Kỳ
            period_year=period_year,
            period_quarter=period_quarter,
            period_month=period_month,
            # Trạng thái
            status=CalculationStatus.DRAFT,
            is_finalized=False,
            # Ghi chú
            calculation_note=(
                f"DT={annual_revenue:,.0f} | CP={annual_expense:,.0f} | "
                f"Level={level.value} | PP={optimal_method.value} | "
                f"GTGT={vat_amount:,.0f} | TNCN={pit_amount:,.0f}"
            ),
            legal_reference=legal_ref,
        )

        if persist:
            self.db.add(calculation)

            # Audit log
            audit = AuditLog(
                user_id=user_id,
                action="tax.calculated",
                resource_type="tax_calculation",
                resource_id=calculation.id,
                new_value=json.dumps({
                    "revenue": str(annual_revenue),
                    "expense": str(annual_expense),
                    "cumulative_revenue": str(annual_revenue),
                    "level": level.value,
                    "vat_rate": str(vat_rate),
                    "vat_amount": str(vat_amount),
                    "pit_method_a": str(pit_method_a_amount),
                    "pit_method_b": str(pit_method_b_amount),
                    "optimal_method": optimal_method.value,
                    "pit_amount": str(pit_amount),
                    "total_tax": str(total_tax),
                    "ledger": ledger,
                }, ensure_ascii=False),
                description=(
                    f"Tính thuế TT 152/2025: Level {level.value}, "
                    f"tổng thuế = {total_tax:,.0f} VNĐ"
                ),
            )
            self.db.add(audit)
            await self.db.flush()

        return calculation

    # ═══════════════════════════════════════════════════════════════
    #  ESTIMATE: Ước tính nhanh (không lưu DB)
    # ═══════════════════════════════════════════════════════════════

    async def estimate_tax(
        self,
        user_id: str,
        industry_group: IndustryGroup,
        period_year: int,
        period_quarter: Optional[int] = None,
        period_month: Optional[int] = None,
        override_revenue: Optional[Decimal] = None,
        override_expense: Optional[Decimal] = None,
    ) -> dict:
        """
        Ước tính thuế KHÔNG lưu DB — dùng cho dashboard preview / what-if.

        Returns dict:
        {
            "revenue", "expense", "cumulative_revenue",
            "revenue_level", "level_label",
            "vat_rate", "vat_amount",
            "pit_method_a_amount", "pit_method_a_rate",
            "pit_method_b_amount", "pit_method_b_rate",
            "optimal_pit_method", "pit_amount", "pit_rate",
            "total_tax",
            "ledger_template",
            "exempt_threshold", "remaining_to_threshold",
            "threshold_progress",
            "is_exempt",
        }
        """
        calc = await self.calculate_tax_liability(
            user_id=user_id,
            industry_group=industry_group,
            period_year=period_year,
            period_quarter=period_quarter,
            period_month=period_month,
            override_revenue=override_revenue,
            override_expense=override_expense,
            persist=False,
        )

        remaining = max(THRESHOLD_EXEMPT - calc.cumulative_revenue, Decimal("0"))
        progress = (
            min(calc.cumulative_revenue / THRESHOLD_EXEMPT, Decimal("1"))
            if THRESHOLD_EXEMPT > 0 else Decimal("1")
        )

        level_labels = {
            RevenueLevel.LEVEL_0: "Miễn thuế (DT ≤ 500M)",
            RevenueLevel.LEVEL_1: "Bậc 1 (500M < DT ≤ 3 tỷ)",
            RevenueLevel.LEVEL_2: "Bậc 2 (3 tỷ < DT ≤ 50 tỷ)",
            RevenueLevel.LEVEL_3: "Bậc 3 (DT > 50 tỷ)",
        }

        return {
            "revenue": str(calc.revenue),
            "expense": str(calc.expense),
            "cumulative_revenue": str(calc.cumulative_revenue),
            "revenue_level": calc.revenue_level.value,
            "level_label": level_labels.get(calc.revenue_level, ""),
            "vat_rate": str(calc.vat_rate_applied),
            "vat_amount": str(calc.vat_amount),
            "pit_method_a_amount": str(calc.pit_method_a_amount),
            "pit_method_a_rate": str(calc.pit_method_a_rate),
            "pit_method_b_amount": str(calc.pit_method_b_amount),
            "pit_method_b_rate": str(calc.pit_method_b_rate),
            "optimal_pit_method": calc.optimal_pit_method.value,
            "pit_amount": str(calc.pit_amount),
            "pit_rate": str(calc.pit_rate_applied),
            "total_tax": str(calc.total_tax),
            "ledger_template": calc.ledger_template,
            "exempt_threshold": str(THRESHOLD_EXEMPT),
            "remaining_to_threshold": str(remaining),
            "threshold_progress": str(_round_vnd(progress)),
            "is_exempt": calc.revenue_level == RevenueLevel.LEVEL_0,
        }

    # ═══════════════════════════════════════════════════════════════
    #  FINALIZE: Khoá sổ thuế cho kỳ
    # ═══════════════════════════════════════════════════════════════

    async def finalize_period(
        self,
        user_id: str,
        industry_group: IndustryGroup,
        period_year: int,
        period_quarter: Optional[int] = None,
        period_month: Optional[int] = None,
    ) -> TaxCalculation:
        """
        Khoá sổ thuế cho kỳ (tháng/quý).

        Quy trình:
        1. Kiểm tra xem đã có phiếu FINALIZED cho kỳ này chưa.
        2. Nếu có phiếu DRAFT → upgrade thành FINALIZED.
        3. Nếu chưa có → tính mới rồi khoá luôn.
        4. Sau khi khoá, không cho chỉnh sửa (phải dùng amend).

        Raises:
            BadRequestException nếu kỳ đã được khoá.
        """
        # Kiểm tra đã finalize chưa
        stmt = (
            select(TaxCalculation)
            .where(
                and_(
                    TaxCalculation.user_id == user_id,
                    TaxCalculation.period_year == period_year,
                    TaxCalculation.is_finalized == True,  # noqa: E712
                )
            )
        )
        if period_quarter:
            stmt = stmt.where(TaxCalculation.period_quarter == period_quarter)
        if period_month:
            stmt = stmt.where(TaxCalculation.period_month == period_month)

        result = await self.db.execute(stmt)
        existing = result.scalar_one_or_none()

        if existing:
            raise BadRequestException(
                f"Kỳ {period_year}"
                + (f"/Q{period_quarter}" if period_quarter else "")
                + (f"/T{period_month}" if period_month else "")
                + " đã được khoá sổ. Sử dụng chức năng điều chỉnh nếu cần."
            )

        # Tìm phiếu DRAFT hiện có
        stmt_draft = (
            select(TaxCalculation)
            .where(
                and_(
                    TaxCalculation.user_id == user_id,
                    TaxCalculation.period_year == period_year,
                    TaxCalculation.status == CalculationStatus.DRAFT,
                )
            )
        )
        if period_quarter:
            stmt_draft = stmt_draft.where(TaxCalculation.period_quarter == period_quarter)
        if period_month:
            stmt_draft = stmt_draft.where(TaxCalculation.period_month == period_month)
        stmt_draft = stmt_draft.order_by(TaxCalculation.calculated_at.desc()).limit(1)

        result = await self.db.execute(stmt_draft)
        draft = result.scalar_one_or_none()

        if draft:
            # Upgrade DRAFT → FINALIZED
            draft.status = CalculationStatus.FINALIZED
            draft.is_finalized = True
            draft.finalized_at = datetime.now(timezone.utc)
            calc = draft
        else:
            # Tính mới rồi khoá luôn
            calc = await self.calculate_tax_liability(
                user_id=user_id,
                industry_group=industry_group,
                period_year=period_year,
                period_quarter=period_quarter,
                period_month=period_month,
                persist=True,
            )
            calc.status = CalculationStatus.FINALIZED
            calc.is_finalized = True
            calc.finalized_at = datetime.now(timezone.utc)

        # Audit log
        audit = AuditLog(
            user_id=user_id,
            action="tax.finalized",
            resource_type="tax_calculation",
            resource_id=calc.id,
            new_value=json.dumps({
                "period_year": period_year,
                "period_quarter": period_quarter,
                "period_month": period_month,
                "total_tax": str(calc.total_tax),
            }),
            description=(
                f"Khoá sổ thuế kỳ {period_year}"
                + (f"/Q{period_quarter}" if period_quarter else "")
                + f" — tổng thuế {calc.total_tax:,.0f} VNĐ"
            ),
        )
        self.db.add(audit)
        await self.db.flush()

        logger.info(
            f"[TaxEngine] Khoá sổ: user={user_id}, "
            f"kỳ={period_year}/Q{period_quarter}, total={calc.total_tax:,.0f}"
        )
        return calc

    # ═══════════════════════════════════════════════════════════════
    #  BACKWARD COMPAT: Wrapper cho legacy API
    # ═══════════════════════════════════════════════════════════════

    async def estimate(
        self,
        revenue: Decimal,
        industry_code: str,
        calculation_date: Optional[date] = None,
    ) -> dict:
        """
        Legacy compatibility — ước tính thuế đơn giản theo industry_code.
        Dùng cho endpoint /tax/estimate cũ khi chưa migrate hoàn toàn.
        """
        calc_date = calculation_date or date.today()
        revenue = _d(revenue)

        try:
            rule = await self._get_rule_by_industry_code(industry_code, calc_date)
        except TaxRuleNotFoundException:
            raise

        level = self.determine_revenue_level(revenue)
        vat_amount = _round_vnd(revenue * _d(rule.vat_rate))
        pit_amount = _round_vnd(revenue * _d(rule.pit_rate))
        total_tax = vat_amount + pit_amount

        return {
            "revenue": str(revenue),
            "vat_rate": str(rule.vat_rate),
            "pit_rate": str(rule.pit_rate),
            "vat_amount": str(vat_amount),
            "pit_amount": str(pit_amount),
            "total_tax": str(total_tax),
            "rule_code": rule.rule_code,
            "legal_reference": rule.legal_reference,
            "revenue_level": level.value,
            "is_exempt": level == RevenueLevel.LEVEL_0,
            "ledger_template": self.get_required_ledger(revenue),
        }

    async def calculate(
        self,
        user_id: str,
        revenue: Decimal,
        industry_code: str,
        expense: Decimal = Decimal("0"),
        calculation_date: Optional[date] = None,
        transaction_id: Optional[str] = None,
        period_year: Optional[int] = None,
        period_quarter: Optional[int] = None,
        period_month: Optional[int] = None,
    ) -> TaxCalculation:
        """
        Legacy compatibility — tính thuế đơn giản và lưu DB.
        Dùng cho endpoint /tax/calculate cũ.
        """
        calc_date = calculation_date or date.today()
        revenue = _d(revenue)
        expense = _d(expense)

        rule = await self._get_rule_by_industry_code(industry_code, calc_date)

        level = self.determine_revenue_level(revenue)
        vat_rate = _d(rule.vat_rate)
        pit_rate = _d(rule.pit_rate)
        vat_amount = _round_vnd(revenue * vat_rate)
        pit_amount = _round_vnd(revenue * pit_rate)
        total_tax = vat_amount + pit_amount

        calculation = TaxCalculation(
            user_id=user_id,
            transaction_id=transaction_id,
            tax_rule_id=rule.id,
            revenue=revenue,
            expense=expense,
            cumulative_revenue=revenue,
            vat_amount=vat_amount,
            vat_rate_applied=vat_rate,
            pit_method_a_amount=pit_amount,
            pit_method_a_rate=pit_rate,
            pit_method_b_amount=Decimal("0"),
            pit_method_b_rate=Decimal("0"),
            pit_amount=pit_amount,
            pit_rate_applied=pit_rate,
            optimal_pit_method=PITMethod.RATE_ON_REVENUE,
            total_tax=total_tax,
            revenue_level=level,
            ledger_template=self.get_required_ledger(revenue),
            period_year=period_year or calc_date.year,
            period_quarter=period_quarter or ((calc_date.month - 1) // 3 + 1),
            period_month=period_month or calc_date.month,
            status=CalculationStatus.DRAFT,
            is_finalized=False,
            calculation_note=(
                f"Legacy calc | Rule: {rule.rule_code} | "
                f"Ref: {rule.legal_reference or 'N/A'}"
            ),
            legal_reference=rule.legal_reference,
        )
        self.db.add(calculation)

        # Audit log
        audit = AuditLog(
            user_id=user_id,
            action="tax.calculated",
            resource_type="tax_calculation",
            resource_id=calculation.id,
            new_value=json.dumps({
                "revenue": str(revenue),
                "vat_rate": str(vat_rate),
                "pit_rate": str(pit_rate),
                "vat_amount": str(vat_amount),
                "pit_amount": str(pit_amount),
                "total_tax": str(total_tax),
                "rule_code": rule.rule_code,
            }),
            description=f"Legacy tax calc: rule {rule.rule_code}",
        )
        self.db.add(audit)
        await self.db.flush()
        return calculation
