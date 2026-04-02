"""
AI Service — Google Gemini integration for RevTax.

Features:
  - OCR: Bóc tách dữ liệu từ ảnh hóa đơn (delegates to OCRScannerService)
  - Smart Classification: Phân loại giao dịch bằng Gemini
  - Financial Insights: Phân tích xu hướng tài chính
"""
import json
import asyncio
from typing import Optional
from loguru import logger

import google.generativeai as genai
from google.api_core import exceptions as google_exceptions
from app.core.config import get_settings

settings = get_settings()

# ── Model fallback chain ─────────────────────────────────────
# Mỗi model có quota riêng trên free tier → fallback khi 1 model bị 429
GEMINI_MODELS = [
    "gemini-2.0-flash",
    "gemini-2.0-flash-lite",
    "gemini-2.5-flash",
]


def _parse_json_response(text: str) -> dict:
    """Parse JSON từ Gemini response, xử lý markdown code fences."""
    text = text.strip()
    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
        text = text.strip()
    return json.loads(text)


def _is_rate_limit_error(e: Exception) -> bool:
    """Kiểm tra có phải lỗi 429 rate limit không."""
    if isinstance(e, google_exceptions.ResourceExhausted):
        return True
    return "429" in str(e)


class AIService:
    """Google Gemini AI integration for RevTax."""

    def __init__(self):
        genai.configure(api_key=settings.gemini_api_key)
        # Tạo sẵn tất cả models trong fallback chain
        self._models = {
            name: genai.GenerativeModel(name) for name in GEMINI_MODELS
        }
        self.model = self._models[GEMINI_MODELS[0]]  # default model

    async def _call_with_retry(self, coro_factory, description: str = "API call"):
        """
        Gọi Gemini API với fallback tự động qua nhiều model khi gặp 429.
        coro_factory: callable(model_name, model) → coroutine
        """
        last_error = None
        for model_name in GEMINI_MODELS:
            model = self._models[model_name]
            try:
                return await coro_factory(model_name, model)
            except Exception as e:
                if _is_rate_limit_error(e):
                    last_error = e
                    logger.warning(
                        f"Gemini 429 ({description}) trên {model_name}, "
                        f"chuyển sang model tiếp theo..."
                    )
                    continue
                else:
                    raise  # Non-429 errors propagate immediately

        # Tất cả model đều bị 429 → retry model đầu tiên sau delay
        logger.warning(
            f"Tất cả Gemini models bị 429 ({description}), "
            f"đợi 15s rồi thử lại..."
        )
        await asyncio.sleep(15)
        try:
            return await coro_factory(GEMINI_MODELS[0], self.model)
        except Exception:
            raise last_error  # Raise original error

    # ── OCR Receipt ───────────────────────────────────────────────

    async def ocr_receipt(self, image_bytes: bytes, mime_type: str = "image/jpeg") -> dict:
        """
        Bóc tách thông tin từ ảnh hóa đơn bằng Gemini Vision.

        Note: Endpoint /scan/* dùng OCRScannerService (đầy đủ hơn).
        Endpoint /ai/ocr-receipt dùng hàm này (legacy, format đơn giản hơn).
        """
        prompt = """Bạn là AI chuyên bóc tách dữ liệu hóa đơn tài chính Việt Nam.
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

Trả về ONLY JSON. Nếu không đọc được trường nào, để null."""
        try:
            image_part = {"mime_type": mime_type, "data": image_bytes}
            response = await self._call_with_retry(
                lambda name, m: m.generate_content_async([prompt, image_part]),
                description="OCR"
            )
            result = _parse_json_response(response.text)
            logger.info(f"OCR result: {result.get('description', 'N/A')} - {result.get('amount', 0)}")
            return result
        except json.JSONDecodeError:
            logger.error("OCR JSON parse error")
            return {"error": "Không thể đọc hóa đơn. Vui lòng chụp rõ hơn.", "confidence": 0}
        except Exception as e:
            logger.error(f"OCR error: {e}")
            return {"error": str(e), "confidence": 0}

    # ── Smart Classification ──────────────────────────────────────

    async def classify_transaction(self, description: str, amount: float, is_income: bool) -> dict:
        """
        Phân loại giao dịch bằng Gemini — dùng khi rule-based classification trả về unknown.

        Returns: {category, category_label, sub_category, confidence, reasoning}
        """
        prompt = f"""Bạn là AI phân loại giao dịch tài chính cho hộ kinh doanh nhỏ Việt Nam.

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
    "sub_category": "Phân loại chi tiết",
    "confidence": 0.0-1.0,
    "reasoning": "Lý do ngắn gọn"
}}

Chỉ trả về JSON."""
        try:
            response = await self._call_with_retry(
                lambda name, m: m.generate_content_async(prompt),
                description="classify"
            )
            return _parse_json_response(response.text)
        except Exception as e:
            logger.error(f"AI classify error: {e}")
            return {
                "category": "unknown",
                "category_label": "Chưa phân loại",
                "confidence": 0,
                "reasoning": f"AI error: {str(e)}",
            }

    # ── Financial Insights ────────────────────────────────────────

    async def generate_insights(
        self,
        monthly_revenue: list[dict],
        total_income: float,
        total_expense: float,
        top_categories: list[dict],
    ) -> dict:
        """
        Phân tích xu hướng tài chính và đưa ra khuyến nghị.

        Returns: {summary, trends, recommendations, risk_alerts, tax_tips, health_score}
        """
        profit = total_income - total_expense
        margin = (profit / total_income * 100) if total_income > 0 else 0

        prompt = f"""Bạn là chuyên gia tài chính cho hộ kinh doanh nhỏ Việt Nam.

DỮ LIỆU KINH DOANH:
- Tổng doanh thu: {total_income:,.0f} VND
- Tổng chi phí: {total_expense:,.0f} VND
- Lợi nhuận: {profit:,.0f} VND
- Biên lợi nhuận: {margin:.1f}%

DOANH THU THEO THÁNG:
{json.dumps(monthly_revenue, ensure_ascii=False, indent=2)}

TOP DANH MỤC CHI PHÍ:
{json.dumps(top_categories, ensure_ascii=False, indent=2)}

Phân tích và trả về JSON:
{{
    "summary": "Tóm tắt 2-3 câu về tình hình tài chính",
    "trends": ["Xu hướng 1", "Xu hướng 2"],
    "recommendations": ["Khuyến nghị 1", "Khuyến nghị 2", "Khuyến nghị 3"],
    "risk_alerts": ["Cảnh báo rủi ro nếu có"],
    "tax_tips": ["Mẹo tối ưu thuế 1", "Mẹo 2"],
    "health_score": 0-100
}}

Ngôn ngữ: Tiếng Việt, đơn giản, dễ hiểu. Chỉ trả về JSON."""
        try:
            response = await self._call_with_retry(
                lambda name, m: m.generate_content_async(prompt),
                description="insights"
            )
            return _parse_json_response(response.text)
        except Exception as e:
            logger.error(f"AI insights error: {e}")
            return {
                "summary": "Không thể phân tích lúc này.",
                "trends": [],
                "recommendations": [],
                "risk_alerts": [],
                "health_score": 0,
            }

    # ── AI Chat Assistant ─────────────────────────────────────────

    async def chat_with_context(self, history: list[dict], system_context: str) -> str:
        """
        Trò chuyện với AI (Chatbot) với bối cảnh dữ liệu (RAG).
        history: array tin nhắn dạng [{"role": "user"/"model", "parts": [{"text": "..."}]}] (chuẩn Gemini)
        system_context: System prompt được nhúng ẩn.
        """
        try:
            formatted_history = []
            for msg in history:
                role = msg.get("role")
                parts = msg.get("parts", [])
                text = ""
                if isinstance(parts, list) and len(parts) > 0:
                    text_part = parts[0]
                    text = text_part.get("text", "") if isinstance(text_part, dict) else str(text_part)

                if text:
                    formatted_history.append({"role": role, "parts": [text]})

            if not formatted_history or formatted_history[-1]["role"] != "user":
                return "Lỗi: Tin nhắn cuối cùng không phải từ user."

            latest_msg = formatted_history.pop()["parts"][0]

            async def _chat_factory(model_name, model):
                """Tạo chat model mới cho mỗi fallback attempt."""
                chat_model = genai.GenerativeModel(
                    model_name=model_name,
                    system_instruction=system_context
                )
                chat = chat_model.start_chat(history=formatted_history.copy())
                return await chat.send_message_async(latest_msg)

            response = await self._call_with_retry(_chat_factory, description="chat")
            return response.text
        except Exception as e:
            logger.error(f"AI chat error: {e}")
            return "Xin lỗi, hiện tại hệ thống AI đang quá tải hoặc gặp sự cố. Vui lòng thử lại sau."
