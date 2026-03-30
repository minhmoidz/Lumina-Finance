"""
Transactions API — CRUD, classification, confirmation
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.schemas.transaction import (
    TransactionCreate, TransactionUpdate, TransactionClassify,
    TransactionConfirm, TransactionFilter, TransactionResponse,
    TransactionSummary,
)
from app.schemas.common import APIResponse, PaginatedResponse
from app.services.transaction_service import TransactionService
from app.models.user import User
from app.models.business_profile import BusinessProfile

router = APIRouter(prefix="/transactions", tags=["Transactions"])


@router.get("", response_model=APIResponse[PaginatedResponse[TransactionResponse]])
async def list_transactions(
    type: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    payment_method: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List transactions with optional filters and pagination."""
    service = TransactionService(db)
    filters = TransactionFilter(
        type=type, status=status, category=category,
        payment_method=payment_method, search=search,
        page=page, page_size=page_size,
    )
    transactions, total = await service.get_transactions(current_user.id, filters)
    total_pages = (total + page_size - 1) // page_size

    return APIResponse(data=PaginatedResponse(
        items=[TransactionResponse.model_validate(t) for t in transactions],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    ))


@router.get("/summary", response_model=APIResponse[TransactionSummary])
async def get_summary(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get transaction summary stats."""
    service = TransactionService(db)
    summary = await service.get_summary(current_user.id)
    return APIResponse(data=summary)


@router.get("/{transaction_id}", response_model=APIResponse[TransactionResponse])
async def get_transaction(
    transaction_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get a single transaction by ID."""
    service = TransactionService(db)
    tx = await service.get_transaction(current_user.id, transaction_id)
    return APIResponse(data=TransactionResponse.model_validate(tx))


@router.post("", response_model=APIResponse[TransactionResponse])
async def create_transaction(
    data: TransactionCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Create a new manual transaction."""
    service = TransactionService(db)
    tx = await service.create_transaction(current_user.id, data)
    return APIResponse(
        data=TransactionResponse.model_validate(tx),
        message="Transaction created",
    )


@router.put("/{transaction_id}", response_model=APIResponse[TransactionResponse])
async def update_transaction(
    transaction_id: str,
    data: TransactionUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Update a transaction (before confirmation only)."""
    service = TransactionService(db)
    tx = await service.update_transaction(current_user.id, transaction_id, data)
    return APIResponse(
        data=TransactionResponse.model_validate(tx),
        message="Transaction updated",
    )


@router.delete("/{transaction_id}", response_model=APIResponse)
async def delete_transaction(
    transaction_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete a transaction (cannot delete booked transactions)."""
    service = TransactionService(db)
    await service.delete_transaction(current_user.id, transaction_id)
    return APIResponse(message="Transaction deleted")


@router.post("/{transaction_id}/classify", response_model=APIResponse[TransactionResponse])
async def classify_transaction(
    transaction_id: str,
    data: TransactionClassify,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Classify a transaction (user confirms/edits the category)."""
    service = TransactionService(db)
    tx = await service.classify_transaction(current_user.id, transaction_id, data)
    return APIResponse(
        data=TransactionResponse.model_validate(tx),
        message="Transaction classified",
    )


@router.post("/confirm", response_model=APIResponse[dict])
async def confirm_transactions(
    data: TransactionConfirm,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Confirm classified transactions.
    Triggers: tax calculation → ledger entry generation → status = booked.
    """
    service = TransactionService(db)

    # Get industry code from business profile
    profile = current_user.business_profile
    industry_code = profile.industry_code if profile else "56"

    confirmed = await service.confirm_transactions(
        current_user.id, data.transaction_ids, industry_code
    )

    return APIResponse(
        data={
            "confirmed_count": len(confirmed),
            "confirmed_ids": [tx.id for tx in confirmed],
        },
        message=f"{len(confirmed)} transaction(s) confirmed and booked",
    )
