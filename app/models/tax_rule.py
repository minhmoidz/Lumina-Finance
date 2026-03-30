"""
TaxRule Model — Dynamic tax rules engine (NO hardcoded formulas)
Rules are stored in DB and looked up at calculation time.
"""
import uuid
from datetime import datetime, date, timezone

from sqlalchemy import String, DateTime, Date, Numeric, Boolean, Text, Index
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class TaxRule(Base):
    __tablename__ = "tax_rules"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )

    # ─── Rule Identity ───────────────────────────────
    rule_name: Mapped[str] = mapped_column(String(255), nullable=False)
    rule_code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)  # e.g. "HKD_FOOD_56"
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # ─── Industry ────────────────────────────────────
    industry_code: Mapped[str] = mapped_column(String(10), nullable=False, index=True)  # e.g. "56"
    industry_name: Mapped[str] = mapped_column(String(255), nullable=False)

    # ─── Tax Rates ───────────────────────────────────
    vat_rate: Mapped[float] = mapped_column(Numeric(8, 6), nullable=False)  # e.g. 0.01 = 1%
    pit_rate: Mapped[float] = mapped_column(Numeric(8, 6), nullable=False)  # e.g. 0.005 = 0.5%

    # ─── Thresholds ──────────────────────────────────
    revenue_threshold: Mapped[float] = mapped_column(
        Numeric(18, 2), default=100_000_000  # Ngưỡng doanh thu chịu thuế
    )

    # ─── Validity ────────────────────────────────────
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)  # null = no expiry
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    # ─── Legal Reference ─────────────────────────────
    legal_reference: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )  # e.g. "Thông tư 40/2021/TT-BTC"

    # ─── Timestamps ──────────────────────────────────
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # ─── Indexes ─────────────────────────────────────
    __table_args__ = (
        Index("ix_tax_rules_industry_active", "industry_code", "is_active"),
        Index("ix_tax_rules_effective", "effective_date", "expiry_date"),
    )

    def is_valid_on(self, check_date: date) -> bool:
        """Check if this rule is effective on a given date."""
        if not self.is_active:
            return False
        if check_date < self.effective_date:
            return False
        if self.expiry_date and check_date > self.expiry_date:
            return False
        return True

    def __repr__(self) -> str:
        return f"<TaxRule(code={self.rule_code}, vat={self.vat_rate}, pit={self.pit_rate})>"
