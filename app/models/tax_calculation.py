"""
TaxCalculation Model — Kết quả tính thuế cho HKD theo TT 152/2025/TT-BTC.

Thiết kế:
  - Lưu trữ snapshot đầy đủ cả 2 phương pháp (A & B) cho Level 1.
  - Engine chọn phương pháp tối ưu → ghi vào pit_amount, optimal_method.
  - Trường cumulative_revenue theo dõi tổng DT luỹ kế trong năm → xác định bậc.
  - Trường is_finalized đánh dấu đã khoá sổ (POST /tax/finalize).
  - Mọi giá trị tiền tệ dùng kiểu Decimal (Numeric) — KHÔNG dùng float.

Cơ sở pháp lý:
  - TT 152/2025/TT-BTC, Điều 10: Phương pháp tính TNCN.
  - TT 152/2025/TT-BTC, Điều 7: Thuế suất GTGT theo ngành.
  - NĐ 68/2025/NĐ-CP, Điều 4: Ngưỡng doanh thu miễn thuế 500M VNĐ/năm.
"""
import uuid
import enum
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import String, DateTime, ForeignKey, Numeric, Text, Boolean, Enum, Integer, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.tax_rule import PITMethod, RevenueLevel


class CalculationStatus(str, enum.Enum):
    """Trạng thái phiếu tính thuế."""
    DRAFT = "draft"           # Bản nháp / ước tính realtime
    FINALIZED = "finalized"   # Đã khoá sổ, không chỉnh sửa
    AMENDED = "amended"       # Đã điều chỉnh (có phiếu thay thế)


class TaxCalculation(Base):
    """
    Phiếu tính thuế cho HKD — lưu kết quả tính thuế cho 1 kỳ (tháng/quý).

    Luồng:
      1. POST /tax/estimate  → tạo phiếu status=DRAFT
      2. POST /tax/finalize  → khoá phiếu status=FINALIZED
      3. PUT  /tax/amend     → tạo phiếu mới, đánh phiếu cũ = AMENDED
    """
    __tablename__ = "tax_calculations"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    transaction_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("transactions.id", ondelete="SET NULL"),
        nullable=True,
    )
    tax_rule_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tax_rules.id"), nullable=False,
    )

    # ─── Đầu vào tính toán (Decimal) ────────────────
    revenue: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    expense: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0"))
    cumulative_revenue: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), default=Decimal("0"),
    )  # Tổng DT luỹ kế trong năm tài chính → xác định bậc

    # ─── Kết quả GTGT ───────────────────────────────
    vat_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    vat_rate_applied: Mapped[Decimal] = mapped_column(
        Numeric(8, 6), nullable=False,
    )  # Snapshot thuế suất GTGT đã dùng

    # ─── Kết quả TNCN — Phương pháp A ───────────────
    pit_method_a_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), default=Decimal("0"),
    )  # (DT − 500M) × tỷ lệ ngành
    pit_method_a_rate: Mapped[Decimal] = mapped_column(
        Numeric(8, 6), default=Decimal("0"),
    )

    # ─── Kết quả TNCN — Phương pháp B ───────────────
    pit_method_b_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), default=Decimal("0"),
    )  # (DT − CP) × 15/17/20%
    pit_method_b_rate: Mapped[Decimal] = mapped_column(
        Numeric(8, 6), default=Decimal("0"),
    )

    # ─── Kết quả cuối cùng (phương pháp tối ưu) ────
    pit_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    pit_rate_applied: Mapped[Decimal] = mapped_column(
        Numeric(8, 6), nullable=False,
    )
    optimal_pit_method: Mapped[PITMethod] = mapped_column(
        Enum(PITMethod), nullable=False, default=PITMethod.EXEMPT,
    )  # Phương pháp được chọn (A, B, hoặc exempt)

    # ─── Tổng thuế phải nộp ─────────────────────────
    total_tax: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)

    # ─── Bậc doanh thu áp dụng ──────────────────────
    revenue_level: Mapped[RevenueLevel] = mapped_column(
        Enum(RevenueLevel), nullable=False, default=RevenueLevel.LEVEL_0,
    )

    # ─── Mẫu sổ kế toán áp dụng ────────────────────
    ledger_template: Mapped[str] = mapped_column(
        String(20), nullable=False, default="S1a-HKD",
    )

    # ─── Kỳ tính thuế ──────────────────────────────
    period_year: Mapped[int] = mapped_column(nullable=False)
    period_quarter: Mapped[int | None] = mapped_column(nullable=True)  # 1-4
    period_month: Mapped[int | None] = mapped_column(nullable=True)    # 1-12

    # ─── Trạng thái phiếu ──────────────────────────
    status: Mapped[CalculationStatus] = mapped_column(
        Enum(CalculationStatus), nullable=False, default=CalculationStatus.DRAFT,
    )
    is_finalized: Mapped[bool] = mapped_column(Boolean, default=False)
    finalized_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )

    # ─── Ghi chú & Pháp lý ─────────────────────────
    calculation_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    legal_reference: Mapped[str | None] = mapped_column(
        String(500), nullable=True,
    )  # Căn cứ pháp lý snapshot

    # ─── Timestamps ─────────────────────────────────
    calculated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # ─── Relationships ──────────────────────────────
    transaction: Mapped["Transaction | None"] = relationship(
        back_populates="tax_calculation",
    )
    tax_rule: Mapped["TaxRule"] = relationship()

    # ─── Indexes ────────────────────────────────────
    __table_args__ = (
        Index("ix_taxcalc_user_period", "user_id", "period_year", "period_quarter"),
        Index("ix_taxcalc_user_status", "user_id", "status"),
        Index("ix_taxcalc_finalized", "user_id", "is_finalized"),
    )

    def __repr__(self) -> str:
        return (
            f"<TaxCalculation(id={self.id}, level={self.revenue_level.value}, "
            f"total_tax={self.total_tax}, method={self.optimal_pit_method.value})>"
        )
