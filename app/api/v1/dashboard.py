"""
Dashboard API — Aggregated data for Flutter DashboardScreen
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.schemas.common import APIResponse
from app.services.dashboard_service import DashboardService
from app.models.user import User

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("", response_model=APIResponse[dict])
async def get_dashboard(
    year: int = Query(None, description="Fiscal year (default: current year)"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Get full dashboard data.

    Returns:
    - Tax summary (threshold progress, estimated tax)
    - Monthly revenue chart (last 6 months)
    - Recent transactions (latest 5)
    - Unconfirmed transaction count
    - Linked bank accounts
    """
    service = DashboardService(db)
    data = await service.get_dashboard_data(current_user.id, year)
    return APIResponse(data=data)
