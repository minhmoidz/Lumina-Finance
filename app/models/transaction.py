"""
Transaction Model — Core financial transaction with state machine
States: raw → normalized → classified → confirmed → booked
"""
import uuid
import enum
from datetime import datetime, timezone

from sqlalchemy import (
    String, DateTime, ForeignKey, Numeric, Text, Enum, Index
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class TransactionType(str, enum.Enum):
    INCOME = "income"
    EXPENSE = "expense"


class TransactionCategory(str, enum.Enum):
    REVENUE = "revenue"
    EXPENSE = "expense"
    INTERNAL_TRANSFER = "internal_transfer"
    LOAN = "loan"
    BORROW = "borrow"
    REFUND = "refund"
    UNKNOWN = "unknown"


class TransactionStatus(str, enum.Enum):
    RAW = "raw"
    NORMALIZED = "normalized"
    CLASSIFIED = "classified"
    CONFIRMED = "confirmed"
    BOOKED = "booked"
    REJECTED = "rejected"


class TransactionSource(str, enum.Enum):
    MANUAL = "manual"
    BANK_IMPORT = "bank_import"
    OCR = "ocr"
    API_SYNC = "api_sync"
    CASSO = "casso"
    SEPAY = "sepay"


class PaymentMethod(str, enum.Enum):
    CASH = "cash"
    BANK = "bank"
    MOMO = "momo"
    VISA = "visa"
    OTHER = "other"


# Valid state transitions
VALID_TRANSITIONS: dict[TransactionStatus, list[TransactionStatus]] = {
    TransactionStatus.RAW: [TransactionStatus.NORMALIZED, TransactionStatus.REJECTED],
    TransactionStatus.NORMALIZED: [TransactionStatus.CLASSIFIED, TransactionStatus.REJECTED],
    TransactionStatus.CLASSIFIED: [TransactionStatus.CONFIRMED, TransactionStatus.CLASSIFIED, TransactionStatus.REJECTED],
    TransactionStatus.CONFIRMED: [TransactionStatus.BOOKED],
    TransactionStatus.BOOKED: [],  # Terminal state
    TransactionStatus.REJECTED: [],  # Terminal state
}


class Transaction(Base):
    __tablename__ = "transactions"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # ─── Core Fields ─────────────────────────────────
    description: Mapped[str] = mapped_column(Text, nullable=False)
    amount: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    type: Mapped[TransactionType] = mapped_column(Enum(TransactionType), nullable=False)
    status: Mapped[TransactionStatus] = mapped_column(
        Enum(TransactionStatus), default=TransactionStatus.RAW, nullable=False
    )
    category: Mapped[TransactionCategory] = mapped_column(
        Enum(TransactionCategory), default=TransactionCategory.UNKNOWN, nullable=False
    )
    category_label: Mapped[str] = mapped_column(
        String(100), default="Chưa phân loại", nullable=False
    )

    # ─── Source & Method ─────────────────────────────
    source: Mapped[TransactionSource] = mapped_column(
        Enum(TransactionSource), default=TransactionSource.MANUAL, nullable=False
    )
    payment_method: Mapped[PaymentMethod] = mapped_column(
        Enum(PaymentMethod), default=PaymentMethod.CASH, nullable=False
    )

    # ─── Date & Time ─────────────────────────────────
    transaction_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    # ─── Optional Fields ─────────────────────────────
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    receipt_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    bank_account_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("bank_accounts.id"), nullable=True
    )
    bank_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    bank_balance: Mapped[float | None] = mapped_column(Numeric(18, 2), nullable=True)

    # ─── Tax Estimate (tính ngay khi tạo, trước khi confirm) ──
    # Chỉ áp dụng cho giao dịch THU (income)
    estimated_vat: Mapped[float | None] = mapped_column(Numeric(18, 2), nullable=True)
    estimated_pit: Mapped[float | None] = mapped_column(Numeric(18, 2), nullable=True)
    estimated_tax_total: Mapped[float | None] = mapped_column(Numeric(18, 2), nullable=True)
    # Snapshot rule đã dùng để tính estimate (để audit)
    tax_rule_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("tax_rules.id", ondelete="SET NULL"), nullable=True
    )

    # ─── Raw data preservation (for bank imports) ────
    raw_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_data: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON string

    # ─── Webhook tracking (Casso/Sepay) ──────────────
    external_ref: Mapped[str | None] = mapped_column(String(200), nullable=True)  # External tx ID for dedup
    bank_ref: Mapped[str | None] = mapped_column(String(200), nullable=True)  # Bank reference / FT code

    # ─── Timestamps ──────────────────────────────────
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    booked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # ─── Relationships ───────────────────────────────
    user: Mapped["User"] = relationship(back_populates="transactions")
    bank_account: Mapped["BankAccount | None"] = relationship(back_populates="transactions")
    tax_calculation: Mapped["TaxCalculation | None"] = relationship(
        back_populates="transaction", uselist=False, lazy="selectin"
    )
    ledger_entries: Mapped[list["LedgerEntry"]] = relationship(
        back_populates="transaction", lazy="selectin"
    )

    # ─── Indexes ─────────────────────────────────────
    __table_args__ = (
        Index("ix_transactions_user_date", "user_id", "transaction_date"),
        Index("ix_transactions_user_status", "user_id", "status"),
        Index("ix_transactions_user_type", "user_id", "type"),
        Index("ix_transactions_external_ref", "external_ref", "source", unique=True, postgresql_where="external_ref IS NOT NULL"),
    )

    def can_transition_to(self, target: TransactionStatus) -> bool:
        """Check if this transaction can move to the target status."""
        return target in VALID_TRANSITIONS.get(self.status, [])

    def __repr__(self) -> str:
        return f"<Transaction(id={self.id}, amount={self.amount}, status={self.status})>"
