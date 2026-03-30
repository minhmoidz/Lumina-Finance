"""
BankAccount Model — Linked bank accounts for import
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import String, DateTime, ForeignKey, Numeric, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class BankAccount(Base):
    __tablename__ = "bank_accounts"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )

    bank_name: Mapped[str] = mapped_column(String(100), nullable=False)
    bank_code: Mapped[str] = mapped_column(String(20), nullable=False)  # VCB, TCB, MB...
    account_number: Mapped[str] = mapped_column(String(30), nullable=False)
    account_name: Mapped[str] = mapped_column(String(255), nullable=False)
    current_balance: Mapped[float] = mapped_column(Numeric(18, 2), default=0)

    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    webhook_provider: Mapped[str | None] = mapped_column(String(20), nullable=True)  # "casso" or "sepay"

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    transactions: Mapped[list["Transaction"]] = relationship(back_populates="bank_account")

    @property
    def masked_number(self) -> str:
        """Return masked account number: **** 6789"""
        return f"**** {self.account_number[-4:]}" if len(self.account_number) >= 4 else self.account_number

    def __repr__(self) -> str:
        return f"<BankAccount(id={self.id}, bank={self.bank_name}, number={self.masked_number})>"
