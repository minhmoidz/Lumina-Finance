"""
AI API — Gemini-powered OCR, Classification, Insights
"""
from fastapi import APIRouter, Depends, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.schemas.common import APIResponse
from app.services.ai_service import AIService
from app.models.user import User

router = APIRouter(prefix="/ai", tags=["AI (Gemini)"])

ai_service = AIService()


@router.post("/ocr-receipt", response_model=APIResponse[dict])
async def ocr_receipt(
    file: UploadFile = File(..., description="Receipt/invoice image"),
    current_user: User = Depends(get_current_user),
):
    """
    Bóc tách dữ liệu từ ảnh hóa đơn bằng Gemini Vision AI.

    Accepts: JPEG, PNG, WebP image
    Returns: description, amount, date, category, vendor, invoice_number
    """
    valid_types = ["image/jpeg", "image/png", "image/webp"]
    if file.content_type not in valid_types:
        return APIResponse(success=False, message="Chỉ hỗ trợ ảnh JPEG, PNG, WebP", error_code="INVALID_FILE_TYPE")

    image_bytes = await file.read()
    if len(image_bytes) > 10 * 1024 * 1024:
        return APIResponse(success=False, message="Ảnh vượt quá 10MB", error_code="FILE_TOO_LARGE")

    result = await ai_service.ocr_receipt(image_bytes, file.content_type)

    if "error" in result and result.get("confidence", 1) == 0:
        return APIResponse(success=False, message=result["error"], error_code="OCR_FAILED")

    return APIResponse(data=result, message="Bóc tách hóa đơn thành công")


@router.post("/classify", response_model=APIResponse[dict])
async def classify_transaction(
    description: str,
    amount: float,
    is_income: bool = True,
    current_user: User = Depends(get_current_user),
):
    """
    Phân loại giao dịch thông minh bằng Gemini AI.
    Dùng khi rule-based không xác định được (unknown).
    """
    result = await ai_service.classify_transaction(description, amount, is_income)
    return APIResponse(data=result, message="Phân loại thành công")


@router.post("/insights", response_model=APIResponse[dict])
async def financial_insights(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Phân tích xu hướng tài chính và đề xuất cải thiện bằng Gemini AI.
    """
    from app.services.dashboard_service import DashboardService

    dashboard = DashboardService(db)
    data = await dashboard.get_dashboard_data(current_user.id)

    tax = data.get("tax_summary", {})
    monthly = data.get("monthly_revenue", [])

    result = await ai_service.generate_insights(
        monthly_revenue=monthly,
        total_income=tax.get("annual_revenue", 0),
        total_expense=tax.get("annual_expense", 0),
        top_categories=[],  # TODO: aggregate from transactions
    )

    return APIResponse(data=result, message="Phân tích AI hoàn tất")
