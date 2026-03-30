"""
Ledger API — Accounting books (S1, S6, S7) per TT88
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.schemas.common import APIResponse
from app.schemas.dashboard import LedgerSummaryResponse, LedgerEntryResponse
from app.services.ledger_service import LedgerService
from app.models.ledger_entry import LedgerType
from app.models.user import User

router = APIRouter(prefix="/ledger", tags=["Ledger (Sổ sách)"])


@router.get("/{ledger_type}", response_model=APIResponse[LedgerSummaryResponse])
async def get_ledger(
    ledger_type: str,
    year: int = Query(..., description="Fiscal year"),
    quarter: int = Query(..., ge=1, le=4, description="Quarter (1-4)"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Get accounting ledger entries and summary.

    ledger_type: S1 (Revenue), S6 (Cash), S7 (Bank)
    """
    try:
        lt = LedgerType(ledger_type.upper())
    except ValueError:
        return APIResponse(
            success=False,
            message=f"Invalid ledger type: {ledger_type}. Use S1, S6, or S7",
            error_code="INVALID_LEDGER_TYPE",
        )

    service = LedgerService(db)
    entries = await service.get_ledger(current_user.id, lt, year, quarter)
    summary = await service.get_ledger_summary(current_user.id, lt, year, quarter)

    return APIResponse(data=LedgerSummaryResponse(
        ledger_type=summary["ledger_type"],
        period_year=summary["period_year"],
        period_quarter=summary["period_quarter"],
        opening_balance=summary["opening_balance"],
        total_debit=summary["total_debit"],
        total_credit=summary["total_credit"],
        closing_balance=summary["closing_balance"],
        entry_count=summary["entry_count"],
        entries=[LedgerEntryResponse.model_validate(e) for e in entries],
    ))
