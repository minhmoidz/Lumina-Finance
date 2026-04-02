"""
TaxRule Model — Bảng quy tắc thuế động theo TT 152/2025/TT-BTC.

Cơ sở pháp lý:
  - Thông tư 152/2025/TT-BTC: Hướng dẫn thuế GTGT, TNCN cho HKD/CNKD.
  - Nghị định 68/2025/NĐ-CP: Ngưỡng doanh thu chịu thuế 500 triệu VNĐ/năm.

Thiết kế:
  - Mỗi row = 1 rule cho 1 ngành × 1 bậc doanh thu (level).
  - Dùng kiểu Numeric (Decimal) cho mọi phép toán tiền tệ, KHÔNG dùng float.
  - Hỗ trợ nhiều phương pháp tính TNCN (A: theo doanh thu, B: theo lợi nhuận).
  - Trường ledger_template xác định mẫu sổ kế toán (S1a-HKD, S2a-HKD, …).
"""
import uuid
import enum
from datetime import datetime, date, timezone
from decimal import Decimal

from sqlalchemy import String, DateTime, Date, Numeric, Boolean, Text, Index, Enum, Integer
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


# ── Enum: Ngành nghề kinh doanh ──────────────────────────────────
class IndustryGroup(str, enum.Enum):
    """
    Nhóm ngành nghề theo TT 152/2025/TT-BTC, Phụ lục I.
    Mỗi nhóm có thuế suất GTGT và TNCN riêng.
    """
    GOODS = "goods"                         # Phân phối, cung cấp hàng hoá
    SERVICES = "services"                   # Dịch vụ, xây dựng không bao thầu NVL
    MANUFACTURING = "manufacturing"         # SX, vận tải, xây dựng có bao thầu NVL
    OTHER = "other"                         # Hoạt động khác
    REAL_ESTATE_RENTAL = "real_estate"      # Cho thuê nhà đất, mặt bằng


# ── Enum: Phương pháp tính TNCN ──────────────────────────────────
class PITMethod(str, enum.Enum):
    """
    Phương pháp tính TNCN cho HKD (TT 152/2025, Điều 10).

    - RATE_ON_REVENUE (A): Thuế TNCN = (DT − 500M) × tỷ lệ % ngành.
      Áp dụng cho Level 1 khi HKD không có sổ sách chi phí đầy đủ.
    - PROFIT_BASED (B): Thuế TNCN = (DT − Chi phí hợp lệ) × 15/17/20%.
      Áp dụng cho Level 1 (tuỳ chọn), Level 2, Level 3.
    - EXEMPT: Dưới ngưỡng 500M — miễn thuế.
    """
    RATE_ON_REVENUE = "rate_on_revenue"     # Phương pháp A — tỷ lệ trên DT
    PROFIT_BASED = "profit_based"           # Phương pháp B — trên lợi nhuận
    EXEMPT = "exempt"                       # Miễn thuế (DT ≤ 500M)


# ── Enum: Bậc doanh thu ─────────────────────────────────────────
class RevenueLevel(int, enum.Enum):
    """
    Bậc doanh thu theo TT 152/2025/TT-BTC.

    Level 0: DT ≤ 500M → Miễn GTGT, TNCN. Sổ S1a-HKD.
    Level 1: 500M < DT ≤ 3 tỷ → GTGT = DT × thuế suất ngành.
             TNCN chọn A hoặc B. Sổ S2a/S2b-HKD.
    Level 2: 3 tỷ < DT ≤ 50 tỷ → TNCN = (DT − CP) × 17%. Sổ S2b-HKD.
    Level 3: DT > 50 tỷ → TNCN = (DT − CP) × 20%. Sổ S2b-HKD.
    """
    LEVEL_0 = 0
    LEVEL_1 = 1
    LEVEL_2 = 2
    LEVEL_3 = 3


class TaxRule(Base):
    """
    Quy tắc thuế cho HKD theo TT 152/2025/TT-BTC.

    Mỗi row đại diện cho 1 ngành × 1 bậc doanh thu (level).
    Ví dụ:
      - rule_code = "TT152_GOODS_L1_A" → Hàng hoá, Level 1, Phương pháp A
      - rule_code = "TT152_SERVICES_L2" → Dịch vụ, Level 2, Phương pháp B (bắt buộc)
    """
    __tablename__ = "tax_rules"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )

    # ─── Nhận dạng quy tắc ──────────────────────────
    rule_name: Mapped[str] = mapped_column(String(255), nullable=False)
    rule_code: Mapped[str] = mapped_column(
        String(50), unique=True, nullable=False
    )  # e.g. "TT152_GOODS_L1_A"
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # ─── Ngành nghề ─────────────────────────────────
    industry_code: Mapped[str] = mapped_column(
        String(20), nullable=False, index=True
    )  # Mã ngành cũ (backward compat) hoặc mã VSIC
    industry_group: Mapped[IndustryGroup] = mapped_column(
        Enum(IndustryGroup), nullable=False, default=IndustryGroup.OTHER
    )
    industry_name: Mapped[str] = mapped_column(String(255), nullable=False)

    # ─── Bậc doanh thu ──────────────────────────────
    revenue_level: Mapped[RevenueLevel] = mapped_column(
        Enum(RevenueLevel), nullable=False, default=RevenueLevel.LEVEL_0
    )
    revenue_threshold_min: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("0")
    )  # Ngưỡng dưới (inclusive), VNĐ/năm
    revenue_threshold_max: Mapped[Decimal | None] = mapped_column(
        Numeric(18, 2), nullable=True
    )  # Ngưỡng trên (inclusive), null = không giới hạn

    # ─── Thuế suất ──────────────────────────────────
    vat_rate: Mapped[Decimal] = mapped_column(
        Numeric(8, 6), nullable=False, default=Decimal("0")
    )  # e.g. 0.01 = 1%
    pit_rate: Mapped[Decimal] = mapped_column(
        Numeric(8, 6), nullable=False, default=Decimal("0")
    )  # e.g. 0.005 = 0.5% (dùng cho phương pháp A)
    pit_profit_rate: Mapped[Decimal] = mapped_column(
        Numeric(8, 6), nullable=False, default=Decimal("0")
    )  # Thuế suất TNCN trên lợi nhuận (15%, 17%, 20%) — phương pháp B

    # ─── Phương pháp tính TNCN ──────────────────────
    pit_method: Mapped[PITMethod] = mapped_column(
        Enum(PITMethod), nullable=False, default=PITMethod.EXEMPT
    )

    # ─── Ngưỡng miễn thuế ───────────────────────────
    exempt_threshold: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("500000000")
    )  # Ngưỡng miễn (500M theo NĐ 68/2025)

    # ─── Mẫu sổ kế toán ────────────────────────────
    ledger_template: Mapped[str] = mapped_column(
        String(20), nullable=False, default="S1a-HKD"
    )  # S1a-HKD, S2a-HKD, S2b-HKD

    # ─── Hiệu lực ──────────────────────────────────
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    # ─── Căn cứ pháp lý ────────────────────────────
    legal_reference: Mapped[str | None] = mapped_column(
        String(500), nullable=True
    )  # e.g. "TT 152/2025/TT-BTC, Điều 10, Khoản 2"

    # ─── Phiên bản — để hỗ trợ migration khi thay đổi thông tư ──
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    # ─── Timestamps ─────────────────────────────────
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # ─── Indexes ────────────────────────────────────
    __table_args__ = (
        Index("ix_tax_rules_industry_level", "industry_group", "revenue_level", "is_active"),
        Index("ix_tax_rules_industry_code_active", "industry_code", "is_active"),
        Index("ix_tax_rules_effective", "effective_date", "expiry_date"),
    )

    # ─── Helper methods ─────────────────────────────

    def is_valid_on(self, check_date: date) -> bool:
        """Kiểm tra rule có hiệu lực tại ngày check_date hay không."""
        if not self.is_active:
            return False
        if check_date < self.effective_date:
            return False
        if self.expiry_date and check_date > self.expiry_date:
            return False
        return True

    def revenue_in_range(self, annual_revenue: Decimal) -> bool:
        """Kiểm tra doanh thu có nằm trong bậc của rule này không."""
        if annual_revenue < self.revenue_threshold_min:
            return False
        if self.revenue_threshold_max is not None and annual_revenue > self.revenue_threshold_max:
            return False
        return True

    def __repr__(self) -> str:
        return (
            f"<TaxRule(code={self.rule_code}, group={self.industry_group.value}, "
            f"level={self.revenue_level.value}, vat={self.vat_rate}, pit={self.pit_rate})>"
        )
