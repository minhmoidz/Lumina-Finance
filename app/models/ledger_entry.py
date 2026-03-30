"""
LedgerEntry Model — Accounting books (S1, S6, S7) per Thông tư 88/2021
"""
import uuid
import enum
from datetime import datetime, timezone

from sqlalchemy import String, DateTime, ForeignKey, Numeric, Text, Enum, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class LedgerType(str, enum.Enum):
    S1 = "S1"  # Sổ doanh thu (Revenue ledger)
    S6 = "S6"  # Sổ tiền mặt (Cash ledger)
    S7 = "S7"  # Sổ ngân hàng (Bank ledger)


class LedgerEntry(Base):
    __tablename__ = "ledger_entries"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    transaction_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False
    )

    # ─── Ledger Type ─────────────────────────────────
    ledger_type: Mapped[LedgerType] = mapped_column(Enum(LedgerType), nullable=False)

    # ─── Entry Details ───────────────────────────────
    entry_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    debit: Mapped[float] = mapped_column(Numeric(18, 2), default=0)   # Nợ
    credit: Mapped[float] = mapped_column(Numeric(18, 2), default=0)  # Có
    balance: Mapped[float] = mapped_column(Numeric(18, 2), default=0) # Số dư

    # ─── Period ──────────────────────────────────────
    period_year: Mapped[int] = mapped_column(nullable=False)
    period_quarter: Mapped[int] = mapped_column(nullable=False)  # 1-4
    period_month: Mapped[int] = mapped_column(nullable=False)    # 1-12

    # ─── Reference ───────────────────────────────────
    reference_number: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # ─── Timestamps ──────────────────────────────────
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    # ─── Relationships ───────────────────────────────
    transaction: Mapped["Transaction"] = relationship(back_populates="ledger_entries")

    # ─── Indexes ─────────────────────────────────────
    __table_args__ = (
        Index("ix_ledger_user_type_period", "user_id", "ledger_type", "period_year", "period_quarter"),
        Index("ix_ledger_user_date", "user_id", "entry_date"),
    )

    def __repr__(self) -> str:
        return f"<LedgerEntry(id={self.id}, type={self.ledger_type}, debit={self.debit}, credit={self.credit})>"
