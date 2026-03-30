"""
Report Model — Generated PDF reports
"""
import uuid
import enum
from datetime import datetime, timezone

from sqlalchemy import String, DateTime, ForeignKey, Enum, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ReportType(str, enum.Enum):
    TAX_DECLARATION = "tax_declaration"  # Tờ khai thuế
    REVENUE_LEDGER = "revenue_ledger"    # Sổ S1
    CASH_LEDGER = "cash_ledger"          # Sổ S6
    BANK_LEDGER = "bank_ledger"          # Sổ S7
    MONTHLY_SUMMARY = "monthly_summary"
    QUARTERLY_SUMMARY = "quarterly_summary"
    ANNUAL_SUMMARY = "annual_summary"


class ReportStatus(str, enum.Enum):
    GENERATING = "generating"
    COMPLETED = "completed"
    FAILED = "failed"


class Report(Base):
    __tablename__ = "reports"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )

    report_type: Mapped[ReportType] = mapped_column(Enum(ReportType), nullable=False)
    report_name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[ReportStatus] = mapped_column(
        Enum(ReportStatus), default=ReportStatus.GENERATING
    )

    # ─── Period ──────────────────────────────────────
    period_year: Mapped[int] = mapped_column(nullable=False)
    period_quarter: Mapped[int | None] = mapped_column(nullable=True)
    period_month: Mapped[int | None] = mapped_column(nullable=True)

    # ─── File ────────────────────────────────────────
    file_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    file_size: Mapped[int | None] = mapped_column(nullable=True)  # bytes

    # ─── Timestamps ──────────────────────────────────
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # ─── Error ───────────────────────────────────────
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    def __repr__(self) -> str:
        return f"<Report(id={self.id}, type={self.report_type}, status={self.status})>"
