"""
Bank Import API — CSV upload and processing
"""
from fastapi import APIRouter, Depends, UploadFile, File, Form
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.schemas.transaction import BankImportResponse, TransactionResponse
from app.schemas.common import APIResponse
from app.services.bank_import_service import BankImportService
from app.models.user import User

router = APIRouter(prefix="/import", tags=["Bank Import"])


@router.post("/bank-csv", response_model=APIResponse[BankImportResponse])
async def import_bank_csv(
    file: UploadFile = File(..., description="CSV bank statement file"),
    bank_code: str = Form("GENERIC", description="Bank code: VCB, TCB, MB, GENERIC"),
    bank_account_id: Optional[str] = Form(None, description="Linked bank account ID"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Import bank statement CSV file.

    Pipeline:
    1. Parse CSV rows
    2. Normalize descriptions & amounts
    3. Auto-classify transactions
    4. Return summary + preview for user confirmation

    Supported banks: Vietcombank (VCB), Techcombank (TCB), Generic CSV

    CSV columns (generic): date, description, debit, credit, balance
    """
    # Validate file type
    if not file.filename.lower().endswith((".csv", ".txt")):
        return APIResponse(
            success=False,
            message="Only CSV files are supported",
            error_code="INVALID_FILE_TYPE",
        )

    # Read file content
    content = await file.read()
    if len(content) > 10 * 1024 * 1024:  # 10MB limit
        return APIResponse(
            success=False,
            message="File size exceeds 10MB limit",
            error_code="FILE_TOO_LARGE",
        )

    # Process import
    service = BankImportService(db)
    result = await service.import_csv(
        user_id=current_user.id,
        file_content=content,
        bank_code=bank_code,
        bank_account_id=bank_account_id,
    )

    # Build response
    tx_responses = [
        TransactionResponse.model_validate(tx)
        for tx in result["transactions"][:50]  # Limit preview to 50
    ]

    return APIResponse(
        data=BankImportResponse(
            total_rows=result["total_rows"],
            imported_count=result["imported_count"],
            skipped_count=result["skipped_count"],
            errors=result["errors"],
            transactions=tx_responses,
        ),
        message=f"Imported {result['imported_count']} transactions from {file.filename}",
    )
