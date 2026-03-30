"""
BusinessProfile Model — Tax & business information for each user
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

    # Business info
    business_name: Mapped[str] = mapped_column(String(255), nullable=False)
    tax_id: Mapped[str | None] = mapped_column(String(20), unique=True, nullable=True)  # MST
    industry_code: Mapped[str] = mapped_column(String(10), nullable=False, default="56")  # Ngành nghề
    industry_name: Mapped[str] = mapped_column(String(255), nullable=False, default="Dịch vụ ăn uống")
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    district: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # Tax thresholds (customizable per business)
    tax_threshold: Mapped[float] = mapped_column(
        Numeric(18, 2), default=500_000_000  # 500 triệu VND
    )

    # ID documents
    id_number: Mapped[str | None] = mapped_column(String(20), nullable=True)  # CCCD

    # Membership tier
    tier: Mapped[str] = mapped_column(String(20), default="free")  # free / silver / gold / platinum

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # Relationships
    user: Mapped["User"] = relationship(back_populates="business_profile")

    def __repr__(self) -> str:
        return f"<BusinessProfile(id={self.id}, business={self.business_name})>"
