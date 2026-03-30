"""
╔══════════════════════════════════════════════════════════════╗
║  AI SERVICE — Google Gemini Integration                      ║
║  ─────────────────────────────────────────────               ║
║  • OCR: Bóc tách dữ liệu từ ảnh hóa đơn                   ║
║  • Smart Classification: Phân loại giao dịch thông minh     ║
║  • Financial Insights: Phân tích xu hướng tài chính         ║
╚══════════════════════════════════════════════════════════════╝
"""
import json
import base64
from typing import Optional
from loguru import logger

import google.generativeai as genai
from app.core.config import get_settings

settings = get_settings()


class AIService:
    """Google Gemini AI integration for Lumina Finance."""

    def __init__(self):
        genai.configure(api_key=settings.gemini_api_key)
        self.model = genai.GenerativeModel("gemini-2.0-flash")
        self.vision_model = genai.GenerativeModel("gemini-2.0-flash")

    # ─── OCR: Bóc tách hóa đơn ──────────────────────────────

    async def ocr_receipt(self, image_bytes: bytes, mime_type: str = "image/jpeg") -> dict:
        """
        Bóc tách thông tin từ ảnh hóa đơn/biên lai sử dụng Gemini Vision.

        Returns:
        {
            "description": "Mua nguyên liệu trà sữa",
            "amount": 2450000,
            "date": "2024-10-24",
            "category": "Nguyên liệu",
            "vendor": "Công ty TNHH Thành Đạt",
            "invoice_number": "HĐ-2024-1892",
            "confidence": 0.95
        }
        """
        prompt = """
Bạn là AI chuyên bóc tách dữ liệu hóa đơn tài chính Việt Nam.
Phân tích ảnh hóa đơn/biên lai này và trích xuất thông tin theo format JSON:

{
    "description": "Mô tả ngắn gọn giao dịch (tiếng Việt)",
    "amount": số_tiền_VND (number, không có dấu chấm phẩy),
    "date": "YYYY-MM-DD",
    "category": "Một trong: Bán hàng, Nguyên liệu, Chi phí cố định, Nhân sự, Vật tư, Dịch vụ, Sửa chữa, Khác",
    "vendor": "Tên nhà cung cấp/khách hàng",
    "invoice_number": "Số hóa đơn (nếu có)",
    "tax_amount": số_thuế (nếu có, number),
    "payment_method": "cash hoặc bank",
    "is_income": true/false,
    "confidence": 0.0-1.0 (độ tin cậy)
}

CHÚ Ý:
- Trả về ONLY JSON, không có text giải thích
- Nếu không đọc được trường nào, để null
- Số tiền phải là số nguyên (VND)
- Ưu tiên chính xác hơn đoán sai
"""
        try:
            image_part = {
                "mime_type": mime_type,
                "data": image_bytes,
            }
            response = self.vision_model.generate_content([prompt, image_part])
            result_text = response.text.strip()

            # Parse JSON from response
            if result_text.startswith("```"):
                result_text = result_text.split("```")[1]
                if result_text.startswith("json"):
                    result_text = result_text[4:]
                result_text = result_text.strip()

            result = json.loads(result_text)
            logger.info(f"OCR result: {result.get('description', 'N/A')} - {result.get('amount', 0)}")
            return result

        except json.JSONDecodeError:
            logger.error(f"OCR JSON parse error: {result_text[:200]}")
            return {"error": "Không thể đọc hóa đơn. Vui lòng chụp rõ hơn.", "confidence": 0}
        except Exception as e:
            logger.error(f"OCR error: {e}")
            return {"error": str(e), "confidence": 0}

    # ─── Smart Classification ────────────────────────────────

    async def classify_transaction(self, description: str, amount: float, is_income: bool) -> dict:
        """
        Phân loại giao dịch thông minh sử dụng Gemini.
        Dùng khi rule-based classification không tự tin (unknown).

        Returns:
        {
            "category": "revenue/expense/internal_transfer/loan/borrow/refund",
            "category_label": "Bán hàng",
            "confidence": 0.92,
            "reasoning": "Mô tả chứa từ khóa 'bán hàng' và là giao dịch thu"
        }
        """
        prompt = f"""
Bạn là AI phân loại giao dịch tài chính cho hộ kinh doanh nhỏ Việt Nam.

GIAO DỊCH:
- Mô tả: "{description}"
- Số tiền: {amount:,.0f} VND
- Loại: {"Thu" if is_income else "Chi"}

PHÂN LOẠI vào một trong các nhóm sau:
THU: revenue (Bán hàng/Dịch vụ), refund (Hoàn tiền), loan (Cho vay)
CHI: expense (Chi phí), borrow (Vay/Trả nợ), internal_transfer (Chuyển nội bộ)

Trả về JSON:
{{
    "category": "category_code",
    "category_label": "Tên tiếng Việt",
    "sub_category": "Phân loại chi tiết (Nguyên liệu, Nhân sự, v.v.)",
    "confidence": 0.0-1.0,
    "reasoning": "Lý do ngắn gọn"
}}

Chỉ trả về JSON, không giải thích thêm.
"""
        try:
            response = self.model.generate_content(prompt)
            result_text = response.text.strip()

            if result_text.startswith("```"):
                result_text = result_text.split("```")[1]
                if result_text.startswith("json"):
                    result_text = result_text[4:]
                result_text = result_text.strip()

            return json.loads(result_text)
        except Exception as e:
            logger.error(f"AI classify error: {e}")
            return {
                "category": "unknown",
                "category_label": "Chưa phân loại",
                "confidence": 0,
                "reasoning": f"AI error: {str(e)}",
            }

    # ─── Financial Insights ──────────────────────────────────

    async def generate_insights(
        self,
        monthly_revenue: list[dict],
        total_income: float,
        total_expense: float,
        top_categories: list[dict],
    ) -> dict:
        """
        Phân tích xu hướng tài chính và đưa ra khuyến nghị.

        Returns:
        {
            "summary": "Tóm tắt tình hình tài chính",
            "trends": ["Xu hướng 1", "Xu hướng 2"],
            "recommendations": ["Khuyến nghị 1", "Khuyến nghị 2"],
            "risk_alerts": ["Cảnh báo 1"]
        }
        """
        prompt = f"""
Bạn là chuyên gia tài chính cho hộ kinh doanh nhỏ Việt Nam.

DỮ LIỆU KINH DOANH:
- Tổng doanh thu: {total_income:,.0f} VND
- Tổng chi phí: {total_expense:,.0f} VND
- Lợi nhuận: {total_income - total_expense:,.0f} VND
- Biên lợi nhuận: {((total_income - total_expense) / total_income * 100) if total_income > 0 else 0:.1f}%

DOANH THU THEO THÁNG:
{json.dumps(monthly_revenue, ensure_ascii=False, indent=2)}

TOP DANH MỤC CHI PHÍ:
{json.dumps(top_categories, ensure_ascii=False, indent=2)}

Phân tích và trả về JSON:
{{
    "summary": "Tóm tắt 2-3 câu về tình hình tài chính",
    "trends": ["Xu hướng 1 (ngắn gọn)", "Xu hướng 2"],
    "recommendations": ["Khuyến nghị hành động 1", "Khuyến nghị 2", "Khuyến nghị 3"],
    "risk_alerts": ["Cảnh báo rủi ro nếu có"],
    "tax_tips": ["Mẹo tối ưu thuế 1", "Mẹo 2"],
    "health_score": 0-100
}}

Ngôn ngữ: Tiếng Việt, đơn giản, dễ hiểu cho tiểu thương.
Chỉ trả về JSON.
"""
        try:
            response = self.model.generate_content(prompt)
            result_text = response.text.strip()

            if result_text.startswith("```"):
                result_text = result_text.split("```")[1]
                if result_text.startswith("json"):
                    result_text = result_text[4:]
                result_text = result_text.strip()

            return json.loads(result_text)
        except Exception as e:
            logger.error(f"AI insights error: {e}")
            return {
                "summary": "Không thể phân tích lúc này.",
                "trends": [],
                "recommendations": [],
                "risk_alerts": [],
                "health_score": 0,
            }
