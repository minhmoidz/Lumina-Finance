"""
Dashboard & Ledger Schemas — Maps to Flutter DashboardScreen & LedgerScreen
"""
from pydantic import BaseModel
from typing import Optional


class MonthlyRevenueResponse(BaseModel):
    """Monthly revenue/expense — maps to Flutter revenue chart."""
    month: int
    year: int
    revenue: float
    expense: float
    profit: float


class DashboardResponse(BaseModel):
    """Full dashboard payload — maps to Flutter DashboardScreen."""
    tax_summary: "TaxSummaryResponse"
    monthly_revenue: list[MonthlyRevenueResponse]
    recent_transactions: list["TransactionResponse"]
    unconfirmed_count: int
    linked_accounts: list["BankAccountResponse"]


class BankAccountResponse(BaseModel):
    id: str
    bank_name: str
    bank_code: str
    account_number_masked: str
    account_name: str
    current_balance: float
    is_primary: bool
    last_sync_at: Optional[str]

    model_config = {"from_attributes": True}


class LedgerEntryResponse(BaseModel):
    id: str
    ledger_type: str
    entry_date: str
    description: str
    debit: float
    credit: float
    balance: float
    period_year: int
    period_quarter: int
    period_month: int
    reference_number: Optional[str]
    created_at: str

    model_config = {"from_attributes": True}


class LedgerSummaryResponse(BaseModel):
    """Summary for a specific ledger type and period."""
    ledger_type: str
    period_year: int
    period_quarter: int
    opening_balance: float
    total_debit: float
    total_credit: float
    closing_balance: float
    entry_count: int
    entries: list[LedgerEntryResponse]


# Avoid circular import — use forward references
from app.schemas.tax import TaxSummaryResponse  # noqa: E402
from app.schemas.transaction import TransactionResponse  # noqa: E402
