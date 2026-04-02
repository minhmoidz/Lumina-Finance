"""
Scan API — Camera-based Invoice OCR endpoints.

Endpoints:
  POST /scan/camera              → OCR từ camera frame (base64)
  POST /scan/upload              → OCR từ file upload
  POST /scan/validate            → Kiểm tra chất lượng ảnh (file upload)
  POST /scan/validate-base64     → Kiểm tra chất lượng ảnh (base64)
  POST /scan/ask                 → Hỏi thêm về hóa đơn (multi-turn)
  POST /scan/auto-create         → OCR + tự tạo transaction (file upload)
  POST /scan/camera-auto-create  → OCR + tự tạo transaction (base64)
"""
import base64
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, UploadFile, File, Form
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, Field

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.schemas.common import APIResponse
from app.schemas.transaction import TransactionCreate, TransactionResponse, TransactionTypeEnum, PaymentMethodEnum
from app.services.ocr_scanner_service import OCRScannerService
from app.services.transaction_service import TransactionService
from app.models.user import User

router = APIRouter(prefix="/scan", tags=["Invoice Scanner (Camera OCR)"])

ocr_service = OCRScannerService()


# ── Request Models ────────────────────────────────────────────────

class CameraScanRequest(BaseModel):
    """Request body for camera-based OCR scan."""
    image_base64: str = Field(
        ...,
        description="Base64-encoded image. Supports data URI (data:image/jpeg;base64,...) or raw base64.",
    )
    mime_type: Optional[str] = Field("image/jpeg", description="Image MIME type.")


class AskAboutInvoiceRequest(BaseModel):
    """Request body for asking questions about a scanned invoice."""
    image_base64: str = Field(..., description="Base64-encoded invoice image")
    question: str = Field(..., min_length=1, max_length=500, description="Question about the invoice (Vietnamese)")
    conversation_history: Optional[list[dict]] = Field(None, description="Previous Q&A history for multi-turn")


# ── POST /scan/camera ─────────────────────────────────────────────

@router.post("/camera", response_model=APIResponse[dict])
async def scan_from_camera(
    request: CameraScanRequest,
    current_user: User = Depends(get_current_user),
):
    """
    OCR hóa đơn từ ảnh camera (base64 input).
    Returns: Structured invoice data + transaction-ready data.
    """
    result = await ocr_service.ocr_from_base64(request.image_base64, request.mime_type)

    if "error" in result and result.get("confidence", 1) == 0:
        return APIResponse(success=False, message=result["error"], error_code="OCR_FAILED")

    return APIResponse(
        data={
            "ocr_result": result,
            "transaction_data": ocr_service.map_to_transaction_data(result),
        },
        message="Bóc tách hóa đơn từ camera thành công",
    )


# ── POST /scan/upload ─────────────────────────────────────────────

@router.post("/upload", response_model=APIResponse[dict])
async def scan_from_upload(
    file: UploadFile = File(..., description="Ảnh hóa đơn/biên lai/chuyển khoản (JPEG, PNG, WebP)"),
    scan_type: str = Form("invoice", description="Loại ảnh: invoice (hóa đơn) hoặc bank_transfer (chuyển khoản)"),
    current_user: User = Depends(get_current_user),
):
    """
    Upload ảnh để OCR.
    - scan_type = 'invoice': Hóa đơn, biên lai
    - scan_type = 'bank_transfer': Ảnh chụp chuyển khoản ngân hàng
    Accepted formats: JPEG, PNG, WebP. Max size: 10MB.
    """
    if not ocr_service.is_valid_image_type(file.content_type):
        return APIResponse(success=False, message="Chỉ hỗ trợ ảnh JPEG, PNG, WebP.", error_code="INVALID_FILE_TYPE")

    image_bytes = await file.read()

    if not image_bytes:
        return APIResponse(success=False, message="File ảnh rỗng.", error_code="EMPTY_FILE")
    if len(image_bytes) > 10 * 1024 * 1024:
        return APIResponse(success=False, message="Ảnh vượt quá 10MB.", error_code="FILE_TOO_LARGE")

    result = await ocr_service.ocr_from_file(image_bytes, file.content_type, scan_type=scan_type)

    if "error" in result and result.get("confidence", 1) == 0:
        return APIResponse(success=False, message=result["error"], error_code="OCR_FAILED")

    return APIResponse(
        data={
            "ocr_result": result,
            "transaction_data": ocr_service.map_to_transaction_data(result),
        },
        message="Bóc tách thành công" if scan_type == "invoice" else "Đọc nội dung chuyển khoản thành công",
    )


# ── POST /scan/validate ───────────────────────────────────────────

@router.post("/validate", response_model=APIResponse[dict])
async def validate_image(
    file: UploadFile = File(..., description="Ảnh cần kiểm tra chất lượng"),
    current_user: User = Depends(get_current_user),
):
    """Kiểm tra chất lượng ảnh trước khi OCR (file upload)."""
    if not ocr_service.is_valid_image_type(file.content_type):
        return APIResponse(success=False, message="Định dạng ảnh không hỗ trợ.", error_code="INVALID_FILE_TYPE")

    image_bytes = await file.read()
    if not image_bytes:
        return APIResponse(success=False, message="File rỗng.", error_code="EMPTY_FILE")

    result = await ocr_service.check_image_quality(image_bytes, file.content_type)
    return APIResponse(data=result, message="Kiểm tra chất lượng ảnh hoàn tất")


# ── POST /scan/validate-base64 ────────────────────────────────────

@router.post("/validate-base64", response_model=APIResponse[dict])
async def validate_image_base64(
    request: CameraScanRequest,
    current_user: User = Depends(get_current_user),
):
    """Kiểm tra chất lượng ảnh base64 — dùng cho realtime camera preview."""
    try:
        image_data = request.image_base64
        if "," in image_data:
            image_data = image_data.split(",")[1]
        image_bytes = base64.b64decode(image_data)
    except Exception:
        return APIResponse(success=False, message="Dữ liệu base64 không hợp lệ.", error_code="INVALID_BASE64")

    result = await ocr_service.check_image_quality(image_bytes, request.mime_type)
    return APIResponse(data=result, message="Kiểm tra chất lượng ảnh hoàn tất")


# ── POST /scan/ask ────────────────────────────────────────────────

@router.post("/ask", response_model=APIResponse[dict])
async def ask_about_invoice(
    request: AskAboutInvoiceRequest,
    current_user: User = Depends(get_current_user),
):
    """
    Hỏi thêm về hóa đơn đã chụp. Hỗ trợ multi-turn conversation.
    Ví dụ: "Hóa đơn này có hợp lệ không?", "Tổng tiền trước thuế là bao nhiêu?"
    """
    try:
        image_data = request.image_base64
        mime_type = "image/jpeg"
        if "," in image_data:
            header = image_data.split(",")[0]
            if "image/" in header:
                mime_type = header.split(":")[1].split(";")[0]
            image_data = image_data.split(",")[1]
        image_bytes = base64.b64decode(image_data)
    except Exception:
        return APIResponse(success=False, message="Dữ liệu ảnh base64 không hợp lệ.", error_code="INVALID_BASE64")

    answer = await ocr_service.ask_about_invoice(
        image_bytes=image_bytes,
        mime_type=mime_type,
        question=request.question,
        conversation_history=request.conversation_history,
    )

    return APIResponse(
        data={"question": request.question, "answer": answer},
        message="Trả lời câu hỏi thành công",
    )


# ── POST /scan/auto-create ────────────────────────────────────────

@router.post("/auto-create", response_model=APIResponse[dict])
async def scan_and_create_transaction(
    file: UploadFile = File(..., description="Ảnh hóa đơn"),
    auto_confirm: bool = Form(False),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """OCR hóa đơn (file upload) + tự động tạo Transaction."""
    if not ocr_service.is_valid_image_type(file.content_type):
        return APIResponse(success=False, message="Chỉ hỗ trợ ảnh JPEG, PNG, WebP.", error_code="INVALID_FILE_TYPE")

    image_bytes = await file.read()
    if not image_bytes or len(image_bytes) > 10 * 1024 * 1024:
        return APIResponse(success=False, message="File không hợp lệ (rỗng hoặc > 10MB).", error_code="INVALID_FILE")

    ocr_result = await ocr_service.ocr_from_file(image_bytes, file.content_type)
    if "error" in ocr_result and ocr_result.get("confidence", 1) == 0:
        return APIResponse(success=False, message=ocr_result["error"], error_code="OCR_FAILED")

    tx_data = ocr_service.map_to_transaction_data(ocr_result)
    if tx_data is None:
        return APIResponse(
            success=False,
            message="Không thể trích xuất đủ thông tin để tạo giao dịch. Vui lòng chụp rõ hơn.",
            error_code="INSUFFICIENT_DATA",
        )

    try:
        service = TransactionService(db)
        create_data = TransactionCreate(
            description=tx_data["description"],
            amount=tx_data["amount"],
            type=TransactionTypeEnum(tx_data["type"]),
            category_label=tx_data.get("category_label", "Chưa phân loại"),
            payment_method=PaymentMethodEnum(tx_data.get("payment_method", "cash")),
            transaction_date=datetime.fromisoformat(tx_data["transaction_date"]),
            note=tx_data.get("note"),
        )
        tx = await service.create_transaction(current_user.id, create_data, source="ocr")

        return APIResponse(
            data={
                "ocr_result": ocr_result,
                "transaction": TransactionResponse.model_validate(tx).model_dump(),
                "confidence": ocr_result.get("confidence", 0),
                "auto_confirmed": False,
            },
            message=f"Đã tạo giao dịch từ hóa đơn: {tx_data['description'][:50]}",
        )

    except Exception as e:
        return APIResponse(
            data={"ocr_result": ocr_result, "transaction_data": tx_data, "create_error": str(e)},
            message="OCR thành công nhưng không thể tạo giao dịch tự động. Bạn có thể tạo thủ công từ dữ liệu OCR.",
        )


# ── POST /scan/camera-auto-create ────────────────────────────────

@router.post("/camera-auto-create", response_model=APIResponse[dict])
async def camera_scan_and_create(
    request: CameraScanRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Camera scan (base64) + tự động tạo Transaction trong 1 bước."""
    ocr_result = await ocr_service.ocr_from_base64(request.image_base64, request.mime_type)
    if "error" in ocr_result and ocr_result.get("confidence", 1) == 0:
        return APIResponse(success=False, message=ocr_result["error"], error_code="OCR_FAILED")

    tx_data = ocr_service.map_to_transaction_data(ocr_result)
    if tx_data is None:
        return APIResponse(
            data={"ocr_result": ocr_result},
            success=False,
            message="OCR xong nhưng không đủ dữ liệu tạo giao dịch. Vui lòng chụp rõ hơn.",
            error_code="INSUFFICIENT_DATA",
        )

    try:
        service = TransactionService(db)
        create_data = TransactionCreate(
            description=tx_data["description"],
            amount=tx_data["amount"],
            type=TransactionTypeEnum(tx_data["type"]),
            category_label=tx_data.get("category_label", "Chưa phân loại"),
            payment_method=PaymentMethodEnum(tx_data.get("payment_method", "cash")),
            transaction_date=datetime.fromisoformat(tx_data["transaction_date"]),
            note=tx_data.get("note"),
        )
        tx = await service.create_transaction(current_user.id, create_data, source="ocr")

        return APIResponse(
            data={
                "ocr_result": ocr_result,
                "transaction": TransactionResponse.model_validate(tx).model_dump(),
                "confidence": ocr_result.get("confidence", 0),
            },
            message=f"Đã scan và tạo giao dịch: {tx_data['description'][:50]}",
        )

    except Exception as e:
        return APIResponse(
            data={"ocr_result": ocr_result, "transaction_data": tx_data, "create_error": str(e)},
            message="OCR thành công nhưng lỗi tạo giao dịch. Bạn có thể tạo thủ công.",
        )
