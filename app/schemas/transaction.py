"""
Transaction Schemas — CRUD, filters, state transitions
"""
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime
from enum import Enum


class TransactionTypeEnum(str, Enum):
    income = "income"
    expense = "expense"


class TransactionStatusEnum(str, Enum):
    raw = "raw"
    normalized = "normalized"
    classified = "classified"
    confirmed = "confirmed"
    booked = "booked"
    rejected = "rejected"


class TransactionCategoryEnum(str, Enum):
    revenue = "revenue"
    expense = "expense"
    internal_transfer = "internal_transfer"
    loan = "loan"
    borrow = "borrow"
    refund = "refund"
    unknown = "unknown"


class PaymentMethodEnum(str, Enum):
    cash = "cash"
    bank = "bank"
    momo = "momo"
    visa = "visa"
    other = "other"


# ─── Create / Update ─────────────────────────────────────

class TransactionCreate(BaseModel):
    """Manual transaction creation — maps to Flutter AddTransactionScreen."""
    description: str = Field(..., min_length=1, max_length=500, examples=["Bán 50 ly cà phê"])
    amount: float = Field(..., gt=0, examples=[2500000])
    type: TransactionTypeEnum = Field(..., examples=["income"])
    category_label: str = Field("Chưa phân loại", max_length=100, examples=["Bán hàng"])
    payment_method: PaymentMethodEnum = Field(PaymentMethodEnum.cash)
    transaction_date: datetime = Field(..., examples=["2024-10-24T14:30:00+07:00"])
    note: Optional[str] = Field(None, max_length=1000)
    receipt_url: Optional[str] = None
    bank_account_id: Optional[str] = None


class TransactionUpdate(BaseModel):
    """Update transaction fields (before confirmation)."""
    description: Optional[str] = Field(None, max_length=500)
    amount: Optional[float] = Field(None, gt=0)
    type: Optional[TransactionTypeEnum] = None
    category: Optional[TransactionCategoryEnum] = None
    category_label: Optional[str] = Field(None, max_length=100)
    payment_method: Optional[PaymentMethodEnum] = None
    transaction_date: Optional[datetime] = None
    note: Optional[str] = Field(None, max_length=1000)


class TransactionClassify(BaseModel):
    """User confirms the classification of a transaction."""
    category: TransactionCategoryEnum
    category_label: str = Field(..., max_length=100, examples=["Bán hàng"])


class TransactionConfirm(BaseModel):
    """Confirm a classified transaction → triggers tax calc + ledger."""
    transaction_ids: list[str] = Field(..., min_length=1, max_length=100)


# ─── Filters ─────────────────────────────────────────────

class TransactionFilter(BaseModel):
    type: Optional[TransactionTypeEnum] = None
    status: Optional[TransactionStatusEnum] = None
    category: Optional[TransactionCategoryEnum] = None
    payment_method: Optional[PaymentMethodEnum] = None
    date_from: Optional[datetime] = None
    date_to: Optional[datetime] = None
    search: Optional[str] = None
    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)


# ─── Response ────────────────────────────────────────────

class TransactionResponse(BaseModel):
    id: str
    description: str
    amount: float
    type: TransactionTypeEnum
    status: TransactionStatusEnum
    category: TransactionCategoryEnum
    category_label: str
    payment_method: PaymentMethodEnum
    transaction_date: datetime
    note: Optional[str]
    receipt_url: Optional[str]
    source: str
    bank_reference: Optional[str]
    created_at: datetime
    confirmed_at: Optional[datetime]

    model_config = {
        "from_attributes": True,
        "json_encoders": {datetime: lambda v: v.isoformat() if v else None},
    }



class TransactionSummary(BaseModel):
    """Summary stats for transaction list header."""
    total_count: int
    confirmed_count: int
    pending_count: int
    total_income: float
    total_expense: float
    net: float


# ─── Bank Import ─────────────────────────────────────────

class BankImportResponse(BaseModel):
    """Response after importing bank CSV."""
    total_rows: int
    imported_count: int
    skipped_count: int
    errors: list[str]
    transactions: list[TransactionResponse]
