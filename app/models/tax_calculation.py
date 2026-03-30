"""
TaxCalculation Model — Result of tax engine computation per transaction or period
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import String, DateTime, ForeignKey, Numeric, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class TaxCalculation(Base):
    __tablename__ = "tax_calculations"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    transaction_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True
    )
    tax_rule_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tax_rules.id"), nullable=False
    )

    # ─── Calculation Inputs ──────────────────────────
    revenue: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    expense: Mapped[float] = mapped_column(Numeric(18, 2), default=0)

    # ─── Calculation Outputs ─────────────────────────
    vat_amount: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    pit_amount: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    total_tax: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)

    # ─── Rates used (snapshot) ───────────────────────
    vat_rate_applied: Mapped[float] = mapped_column(Numeric(8, 6), nullable=False)
    pit_rate_applied: Mapped[float] = mapped_column(Numeric(8, 6), nullable=False)

    # ─── Period ──────────────────────────────────────
    period_year: Mapped[int | None] = mapped_column(nullable=True)
    period_quarter: Mapped[int | None] = mapped_column(nullable=True)  # 1-4
    period_month: Mapped[int | None] = mapped_column(nullable=True)  # 1-12

    # ─── Notes ───────────────────────────────────────
    calculation_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    # ─── Timestamps ──────────────────────────────────
    calculated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    # ─── Relationships ───────────────────────────────
    transaction: Mapped["Transaction | None"] = relationship(back_populates="tax_calculation")
    tax_rule: Mapped["TaxRule"] = relationship()

    def __repr__(self) -> str:
        return f"<TaxCalculation(id={self.id}, total_tax={self.total_tax})>"
