"""
AI API — Gemini-powered OCR, Classification, Insights
"""
from fastapi import APIRouter, Depends, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel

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


class AIChatRequest(BaseModel):
    history: list[dict]


@router.post("/chat", response_model=APIResponse[dict])
async def ai_chat(
    data: AIChatRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    RAG-powered AI Chatbot Endpoint.
    Nhận conversation history và nhúng Context thực tế CSDL của user (ngành nghề, doanh thu, thuế)
    để AI trả lời chính xác, mang tính cá nhân hoá cao.
    """
    from datetime import date
    from sqlalchemy import and_, cast, Date, select
    from app.services.dashboard_service import DashboardService
    from app.models.transaction import Transaction

    # Lấy dữ liệu profile, thuế, doanh thu tổng quan
    dashboard = DashboardService(db)
    dash_data = await dashboard.get_dashboard_data(current_user.id)
    
    # Lấy dữ liệu hôm nay (thu/chi/phân loại)
    today = date.today()
    today_txns_query = await db.execute(
        select(Transaction).where(
            and_(
                Transaction.user_id == current_user.id,
                cast(Transaction.transaction_date, Date) == today
            )
        )
    )
    today_txns = today_txns_query.scalars().all()
    
    today_txns_str = "Không có giao dịch nào hôm nay."
    if today_txns:
        today_txns_str = "\n".join([f"- {t.type.value} {float(t.amount):,.0f} VND (Danh mục: {t.category_label}): {t.description}" for t in today_txns])

    # Lấy top 5 giao dịch gần đây để AI biết context sát nhất
    recent_txns = dash_data.get("recent_transactions", [])
    recent_txns_str = "Chưa có giao dịch."
    if recent_txns:
         recent_txns_str = "\n".join([f"- {t['transaction_date'][:10]} | {t['type']} {t['amount']:,.0f} VND ({t['category_label']}): {t['description']}" for t in recent_txns])

    # Tạo Master System Context Inject
    profile = dash_data.get("business_profile") or {}
    tax = dash_data.get("tax_summary") or {}
    
    tax_rule = profile.get("active_tax_rule") or {}
    
    system_context = f"""Bạn là trợ lý AI thuế chuyên nghiệp của ứng dụng RevTax (Dành cho Hộ kinh doanh tại Việt Nam). 
Bạn không bao giờ tự xưng là AI hay mô hình ngôn ngữ lớn, chỉ xưng hô thân thiện, lịch sự và gắn kết như một trợ lý 1-1.

THÔNG TIN NGƯỜI DÙNG HIỆN TẠI (CSDL Thực tế do bạn truy cập):
- Tên: {current_user.full_name}
- Ngành nghề KD: {profile.get("industry_name", "Chưa khai báo")} (Mã ngành: {profile.get("industry_code", "N/A")})
- Mức thuế áp dụng: VAT {tax_rule.get("vat_display", "0%")}, PIT(TNCN) {tax_rule.get("pit_display", "0%")} (Quy định: {tax_rule.get("legal_reference", "")})

TỔNG QUAN TÀI CHÍNH NĂM HIỆN TẠI ({today.year}):
- Doanh thu: {tax.get("annual_revenue", 0):,.0f} VND
- Chi phí: {tax.get("annual_expense", 0):,.0f} VND
- Lợi nhuận: {tax.get("annual_profit", 0):,.0f} VND
- Ngưỡng chịu thuế: {tax.get("tax_threshold", 100_000_000):,.0f} VND (Tiến độ: {tax.get("threshold_progress", 0)*100:.1f}%)
- Lượng doanh thu còn lại để phải nộp thuế: {tax.get("remaining_to_threshold", 0):,.0f} VND
- Thuế GTGT ước tính (VAT): {tax.get("estimated_vat", 0):,.0f} VND
- Thuế TNCN ước tính (PIT): {tax.get("estimated_pit", 0):,.0f} VND
- Tổng thuế phải nộp: {tax.get("total_estimated_tax", 0):,.0f} VND

GIAO DỊCH HÔM NAY ({today.strftime('%d/%m/%Y')}):
{today_txns_str}

5 GIAO DỊCH GẦN NHẤT TRONG HỆ THỐNG:
{recent_txns_str}

Bỏ qua các định dạng markdown code blocks của json. Trả lời trực tiếp câu hỏi của người dùng như đang chat.
Sử dụng chính xác các số liệu trên để trả lời câu hỏi cụ thể như (hôm nay tiêu gì, thuế bao nhiêu, v.v.). Nếu câu hỏi mang tính chung chung không cần số liệu, hãy tư vấn bình thường!
"""

    reply = await ai_service.chat_with_context(data.history, system_context)
    
    return APIResponse(data={"reply": reply}, message="Thành công")

