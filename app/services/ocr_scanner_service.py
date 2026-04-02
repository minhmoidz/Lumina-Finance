"""
OCR Scanner Service — Camera-based invoice scanning using Google Gemini Vision.

Features:
  - Real-time camera frame OCR (base64 input)
  - File upload OCR (multipart)
  - Smart invoice validation & quality check
  - Auto-create transaction from OCR result
  - Multi-turn Q&A conversation about invoice
"""
import json
import base64
from typing import Optional
from datetime import datetime, timezone

from loguru import logger
import google.generativeai as genai

from app.core.config import get_settings

settings = get_settings()


def _clean_json_response(text: str) -> str:
    """Xoá markdown code fences từ Gemini response."""
    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
        text = text.strip()
    return text


class OCRScannerService:
    """
    Camera-based invoice OCR service using Google Gemini Vision.
    Nhận ảnh realtime từ camera (base64 hoặc file upload), gửi tới Gemini Vision,
    trả về structured JSON data cho hóa đơn tài chính.
    """

    def __init__(self):
        genai.configure(api_key=settings.gemini_api_key)
        self.vision_model = genai.GenerativeModel("gemini-2.5-flash-lite")
        self.lite_model = genai.GenerativeModel("gemini-2.5-flash-lite")

    # ── Validate Image Quality ────────────────────────────────────

    async def check_image_quality(self, image_bytes: bytes, mime_type: str = "image/jpeg") -> dict:
        """
        Quick check: ảnh có chứa hóa đơn/biên lai không? Chất lượng ảnh có tốt không?

        Returns: {is_invoice, quality, confidence, suggestion}
        """
        prompt = """Bạn là hệ thống kiểm tra chất lượng ảnh hóa đơn.

Phân tích ảnh này và trả về JSON:
{
    "is_invoice": true/false (có phải ảnh hóa đơn/biên lai/phiếu thu chi không),
    "quality": "good" | "blurry" | "dark" | "partial" | "rotated",
    "confidence": 0.0-1.0,
    "suggestion": "Gợi ý cải thiện (tiếng Việt, null nếu đã tốt)"
}

Chỉ trả về JSON, không giải thích thêm."""

        try:
            image_part = {"mime_type": mime_type, "data": image_bytes}
            response = await self.lite_model.generate_content_async(
                [prompt, image_part],
                generation_config={"temperature": 0.1, "max_output_tokens": 200},
            )
            return json.loads(_clean_json_response(response.text.strip()))

        except Exception as e:
            logger.error(f"Image quality check error: {e}")
            return {
                "is_invoice": False,
                "quality": "unknown",
                "confidence": 0,
                "suggestion": "Không thể kiểm tra ảnh. Vui lòng thử lại.",
            }

    # ── OCR from Camera Frame (base64) ────────────────────────────

    async def ocr_from_base64(self, base64_image: str, mime_type: str = "image/jpeg") -> dict:
        """
        OCR hóa đơn từ ảnh base64 (camera frame từ Flutter).
        Hỗ trợ data URI scheme (data:image/jpeg;base64,...) và raw base64.
        """
        try:
            if "," in base64_image:
                header = base64_image.split(",")[0]
                if "image/" in header:
                    mime_type = header.split(":")[1].split(";")[0]
                base64_image = base64_image.split(",")[1]

            image_bytes = base64.b64decode(base64_image)

            if len(image_bytes) > 10 * 1024 * 1024:
                return {"error": "Ảnh vượt quá 10MB. Vui lòng giảm độ phân giải.", "confidence": 0}

            return await self._perform_ocr(image_bytes, mime_type)

        except base64.binascii.Error:
            logger.error("Invalid base64 image data")
            return {"error": "Dữ liệu ảnh base64 không hợp lệ.", "confidence": 0}
        except Exception as e:
            logger.error(f"OCR from base64 error: {e}")
            return {"error": str(e), "confidence": 0}

    # ── OCR from File Upload ──────────────────────────────────────

    async def ocr_from_file(self, image_bytes: bytes, mime_type: str = "image/jpeg", scan_type: str = "invoice") -> dict:
        """OCR hóa đơn hoặc chuyển khoản từ file upload (multipart/form-data)."""
        if not image_bytes:
            return {"error": "File ảnh rỗng.", "confidence": 0}
        if len(image_bytes) > 10 * 1024 * 1024:
            return {"error": "Ảnh vượt quá 10MB.", "confidence": 0}
        return await self._perform_ocr(image_bytes, mime_type, scan_type=scan_type)

    # ── Core OCR Logic ────────────────────────────────────────────

    async def _perform_ocr(self, image_bytes: bytes, mime_type: str, scan_type: str = "invoice") -> dict:
        """
        Core OCR engine — trích xuất dữ liệu hóa đơn hoặc chuyển khoản tài chính VN.
        """
        if scan_type == "bank_transfer":
            prompt = """Bạn là AI chuyên gia đọc thông tin chuyển khoản ngân hàng Việt Nam.
Analyze the bank transfer screenshot and extract all financial information.

Trích xuất thông tin theo format JSON chính xác:
{
    "description": "Nội dung chuyển khoản (tiếng Việt)",
    "amount": <số_tiền_VND_number>,
    "total_amount": <số_tiền_VND_number>,
    "date": "YYYY-MM-DD",
    "time": "HH:MM:SS hoặc null",
    "sender_name": "Tên người chuyển",
    "sender_account": "Số tài khoản người chuyển (nếu có)",
    "sender_bank": "Tên ngân hàng người chuyển",
    "receiver_name": "Tên người nhận",
    "receiver_account": "Số tài khoản người nhận (nếu có)",
    "receiver_bank": "Tên ngân hàng người nhận",
    "reference_code": "Mã giao dịch/Mã tham chiếu (nếu có)",
    "transfer_content": "Nội dung chuyển khoản gốc (copy nguyên văn)",
    "category": "<Một trong: Bán hàng, Nguyên liệu, Chi phí cố định, Nhân sự, Dịch vụ, Điện nước, Thuê mặt bằng, Vận chuyển, Khác>",
    "vendor": "Tên người chuyển hoặc người nhận (tùy ngữ cảnh)",
    "payment_method": "bank",
    "is_income": <true nếu là tiền chuyển đến (nhận tiền), false nếu là tiền chuyển đi>,
    "invoice_number": null,
    "tax_amount": null,
    "items": [],
    "confidence": <0.0-1.0 độ tin cậy tổng thể>,
    "notes": "Ghi chú thêm nếu có"
}

QUY TẮC:
1. Trả về ONLY JSON, KHÔNG có text giải thích
2. Số tiền phải là số (number), KHÔNG có dấu chấm phẩy
3. Nếu không đọc được trường nào → để null
4. payment_method luôn là "bank" với chuyển khoản
5. is_income: nếu nhìn thấy "Chuyển tiền thành công" → false (đã chuyển đi), nếu "Nhận tiền" → true
6. date phải ở format YYYY-MM-DD"""
        else:
            prompt = """Bạn là AI chuyên gia bóc tách dữ liệu hóa đơn tài chính Việt Nam.
Analyze the invoice/receipt image and extract all financial information.

Trích xuất thông tin theo format JSON chính xác:
{
    "description": "Mô tả ngắn gọn nội dung giao dịch (tiếng Việt, max 100 ký tự)",
    "amount": <số_tiền_VND_number>,
    "tax_amount": <số_thuế_VAT_nếu_có_number_hoặc_null>,
    "total_amount": <tổng_cộng_bao_gồm_thuế_number>,
    "date": "YYYY-MM-DD",
    "time": "HH:MM:SS hoặc null",
    "category": "<Một trong: Bán hàng, Nguyên liệu, Chi phí cố định, Nhân sự, Vật tư, Dịch vụ, Điện nước, Thuê mặt bằng, Vận chuyển, Sửa chữa, Khác>",
    "vendor": "Tên nhà cung cấp/đơn vị phát hành",
    "vendor_tax_code": "Mã số thuế nhà cung cấp (nếu có)",
    "buyer": "Tên người mua/đơn vị mua (nếu có)",
    "buyer_tax_code": "MST người mua (nếu có)",
    "invoice_number": "Số hóa đơn/biên lai (nếu có)",
    "invoice_series": "Ký hiệu hóa đơn (nếu có, VD: 1C24TAA)",
    "payment_method": "cash hoặc bank hoặc momo hoặc visa hoặc other",
    "is_income": <true nếu là thu nhập/bán hàng, false nếu là chi phí>,
    "items": [
        {"name": "Tên hàng hóa/dịch vụ", "quantity": <số_lượng>, "unit_price": <đơn_giá>, "total": <thành_tiền>}
    ],
    "confidence": <0.0-1.0 độ tin cậy tổng thể>,
    "notes": "Ghi chú thêm nếu có (null nếu không)"
}

QUY TẮC QUAN TRỌNG:
1. Trả về ONLY JSON, KHÔNG có text giải thích
2. Số tiền phải là số (number), KHÔNG có dấu chấm phẩy hay ký tự
3. Nếu không đọc được trường nào → để null
4. Ưu tiên chính xác hơn đoán sai
5. Với hóa đơn GTGT: tách riêng amount (trước thuế) và tax_amount (thuế)
6. date phải ở format YYYY-MM-DD (VD: 2024-10-24)
7. Nếu hóa đơn bị mờ/cắt mất → giảm confidence xuống dưới 0.5"""

        try:
            image_part = {"mime_type": mime_type, "data": image_bytes}
            response = await self.vision_model.generate_content_async(
                [prompt, image_part],
                generation_config={
                    "temperature": 0.3,
                    "top_p": 0.8,
                    "top_k": 40,
                    "max_output_tokens": 2048,
                },
            )

            result_text = _clean_json_response(response.text.strip())
            result = json.loads(result_text)

            logger.info(
                f"OCR Success: {result.get('description', 'N/A')} "
                f"- {result.get('total_amount') or result.get('amount', 0):,.0f} VND "
                f"(confidence: {result.get('confidence', 0):.0%})"
            )
            return result

        except json.JSONDecodeError:
            logger.error(f"OCR JSON parse error")
            return {"error": "Không thể đọc hóa đơn. Vui lòng chụp rõ nét và đầy đủ hơn.", "confidence": 0}
        except Exception as e:
            logger.error(f"OCR error: {e}")
            return {"error": str(e), "confidence": 0}

    # ── Ask Question About Invoice ────────────────────────────────

    async def ask_about_invoice(
        self,
        image_bytes: bytes,
        mime_type: str,
        question: str,
        conversation_history: Optional[list[dict]] = None,
    ) -> str:
        """
        Hỏi thêm về hóa đơn, hỗ trợ multi-turn conversation.
        Ví dụ: "Hóa đơn có hợp lệ không?", "Tổng tiền trước thuế là bao nhiêu?"
        """
        system_prompt = """Bạn là trợ lý AI chuyên phân tích hóa đơn tài chính Việt Nam.
Trả lời ngắn gọn, chính xác bằng tiếng Việt.
Dựa trên ảnh hóa đơn được cung cấp để trả lời câu hỏi."""

        context = f"System: {system_prompt}\n\n"
        if conversation_history:
            for msg in conversation_history:
                context += f"{msg['role']}: {msg['content']}\n"
        context += f"\nCâu hỏi hiện tại: {question}"

        try:
            image_part = {"mime_type": mime_type, "data": image_bytes}
            response = await self.vision_model.generate_content_async(
                [context, image_part],
                generation_config={"temperature": 0.7, "top_p": 0.8, "max_output_tokens": 500},
            )
            return response.text.strip()

        except Exception as e:
            logger.error(f"Ask about invoice error: {e}")
            return f"Xin lỗi, không thể phân tích hóa đơn lúc này. Lỗi: {str(e)}"

    # ── Map OCR Result to TransactionCreate ───────────────────────

    def map_to_transaction_data(self, ocr_result: dict) -> dict | None:
        """
        Chuyển kết quả OCR thành dữ liệu để tạo Transaction.

        Returns None nếu OCR không đủ dữ liệu (lỗi hoặc amount <= 0).
        """
        if "error" in ocr_result:
            return None

        try:
            amount = ocr_result.get("total_amount") or ocr_result.get("amount")
            if amount is None or amount <= 0:
                return None

            is_income = ocr_result.get("is_income", False)
            tx_type = "income" if is_income else "expense"

            # Parse date
            date_str = ocr_result.get("date")
            time_str = ocr_result.get("time")
            if date_str:
                if time_str:
                    tx_date = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M:%S")
                else:
                    tx_date = datetime.strptime(date_str, "%Y-%m-%d")
                tx_date = tx_date.replace(tzinfo=timezone.utc)
            else:
                tx_date = datetime.now(timezone.utc)

            # Build description
            description = ocr_result.get("description", "Giao dịch từ OCR")
            vendor = ocr_result.get("vendor")
            if vendor and vendor not in description:
                description = f"{description} - {vendor}"

            # Map payment method
            payment_method = ocr_result.get("payment_method", "cash")
            if payment_method not in ("cash", "bank", "momo", "visa", "other"):
                payment_method = "other"

            # Build note with invoice/transfer details
            note_parts = []
            if ocr_result.get("invoice_number"):
                note_parts.append(f"Số HĐ: {ocr_result['invoice_number']}")
            if ocr_result.get("invoice_series"):
                note_parts.append(f"Ký hiệu: {ocr_result['invoice_series']}")
            if ocr_result.get("vendor_tax_code"):
                note_parts.append(f"MST NCC: {ocr_result['vendor_tax_code']}")
            if ocr_result.get("tax_amount"):
                note_parts.append(f"Thuế VAT: {ocr_result['tax_amount']:,.0f} VND")
            if ocr_result.get("items"):
                note_parts.append(f"Gồm {len(ocr_result['items'])} mặt hàng")
            # Bank transfer specific fields
            if ocr_result.get("sender_name"):
                note_parts.append(f"Người CK: {ocr_result['sender_name']}")
            if ocr_result.get("receiver_name"):
                note_parts.append(f"Người nhận: {ocr_result['receiver_name']}")
            if ocr_result.get("reference_code"):
                note_parts.append(f"Mã GD: {ocr_result['reference_code']}")
            if ocr_result.get("transfer_content"):
                note_parts.append(f"ND: {ocr_result['transfer_content']}")

            return {
                "description": description,
                "amount": float(amount),
                "type": tx_type,
                "category_label": ocr_result.get("category", "Chưa phân loại"),
                "payment_method": payment_method,
                "transaction_date": tx_date.isoformat(),
                "note": " | ".join(note_parts) if note_parts else None,
                "source": "ocr",
                "ocr_confidence": ocr_result.get("confidence", 0),
                "ocr_raw_data": json.dumps(ocr_result, ensure_ascii=False),
            }

        except Exception as e:
            logger.error(f"Map OCR to transaction error: {e}")
            return None

    # ── Utilities ─────────────────────────────────────────────────

    @staticmethod
    def is_valid_image_type(content_type: str) -> bool:
        """Kiểm tra MIME type có được hỗ trợ không."""
        return content_type in {"image/jpeg", "image/png", "image/webp", "image/gif", "image/bmp"}
