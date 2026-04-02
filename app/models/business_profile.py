"""
BusinessProfile Model — Tax & business information, linked directly to active TaxRule.
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import String, DateTime, ForeignKey, Numeric, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class BusinessProfile(Base):
    __tablename__ = "business_profiles"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )

    # ─── Business Info ────────────────────────────────
    business_name: Mapped[str] = mapped_column(String(255), nullable=False)
    tax_id: Mapped[str | None] = mapped_column(String(20), unique=True, nullable=True)  # MST
    id_number: Mapped[str | None] = mapped_column(String(20), nullable=True)            # CCCD chủ hộ

    # ─── Industry ────────────────────────────────────
    industry_code: Mapped[str] = mapped_column(String(10), nullable=False, default="56")
    industry_name: Mapped[str] = mapped_column(String(255), nullable=False, default="Dịch vụ ăn uống")

    # ─── Address ─────────────────────────────────────
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    district: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # ─── Tax ─────────────────────────────────────────
    # FK trực tiếp vào TaxRule đang áp dụng → không cần lookup mỗi lần tạo giao dịch
    active_tax_rule_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("tax_rules.id", ondelete="SET NULL"), nullable=True
    )
    # Ngưỡng doanh thu chịu thuế (500tr theo NĐ 68/2025)
    tax_threshold: Mapped[float] = mapped_column(Numeric(18, 2), default=500_000_000)

    # ─── Membership ──────────────────────────────────
    tier: Mapped[str] = mapped_column(String(20), default="free")  # free / pro / premium

    # ─── Timestamps ──────────────────────────────────
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # ─── Relationships ───────────────────────────────
    user: Mapped["User"] = relationship(back_populates="business_profile")
    active_tax_rule: Mapped["TaxRule | None"] = relationship(
        foreign_keys=[active_tax_rule_id], lazy="selectin"
    )

    def __repr__(self) -> str:
        return f"<BusinessProfile(id={self.id}, business={self.business_name}, industry={self.industry_code})>"
