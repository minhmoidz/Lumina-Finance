"""
╔══════════════════════════════════════════════════════════════╗
║  BANK WEBHOOK API — Receive Real-time Bank Notifications   ║
║  ──────────────────────────────────────────────────────     ║
║  Endpoints:                                                 ║
║  • POST /webhooks/casso   — Casso webhook receiver         ║
║  • POST /webhooks/sepay   — Sepay webhook receiver         ║
║  • GET  /webhooks/status  — Connection status              ║
║  • POST /webhooks/test    — Test webhook manually          ║
╚══════════════════════════════════════════════════════════════╝
"""
from fastapi import APIRouter, Depends, Request, Header, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.config import get_settings
from app.schemas.common import APIResponse
from app.services.bank_webhook_service import BankWebhookService
from app.models.user import User

router = APIRouter(prefix="/webhooks", tags=["Bank Webhooks"])

settings = get_settings()


# ═══════════════════════════════════════════════════════════
#  CASSO WEBHOOK RECEIVER
# ═══════════════════════════════════════════════════════════

@router.post("/casso", response_model=APIResponse[dict])
async def casso_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
    x_casso_signature: str = Header(default="", alias="X-Casso-Signature"),
):
    """
    Nhận webhook từ Casso khi có giao dịch ngân hàng mới.

    Casso sẽ POST dữ liệu giao dịch tới endpoint này mỗi khi
    phát hiện biến động số dư trong tài khoản ngân hàng đã liên kết.

    Flow: Bank → Casso → Webhook → Lumina Backend → Auto-classify
    """
    body = await request.body()
    payload = await request.json()

    # Verify signature
    if not BankWebhookService.verify_casso_webhook(body, x_casso_signature):
        raise HTTPException(status_code=401, detail="Invalid webhook signature")

    # Get user from webhook config (stored in Casso settings)
    # In production: lookup user by bank account or API key
    user_id = await _resolve_user_from_bank(
        db,
        payload.get("data", [{}])[0].get("bank_sub_acc_id", ""),
        "casso",
    )

    if not user_id:
        return APIResponse(
            success=False,
            message="Không tìm thấy user liên kết với tài khoản ngân hàng này",
            error_code="USER_NOT_FOUND",
        )

    service = BankWebhookService(db)
    results = await service.process_casso_webhook(payload, user_id)

    created_count = sum(1 for r in results if r.get("status") == "created")
    duplicate_count = sum(1 for r in results if r.get("status") == "duplicate")

    return APIResponse(
        data={
            "processed": len(results),
            "created": created_count,
            "duplicates": duplicate_count,
            "transactions": results,
        },
        message=f"Đã xử lý {created_count} giao dịch mới từ Casso",
    )


# ═══════════════════════════════════════════════════════════
#  SEPAY WEBHOOK RECEIVER
# ═══════════════════════════════════════════════════════════

@router.post("/sepay", response_model=APIResponse[dict])
async def sepay_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
    authorization: str = Header(default=""),
):
    """
    Nhận webhook từ Sepay khi có giao dịch ngân hàng mới.

    Sepay gửi từng giao dịch riêng lẻ (khác Casso gửi batch).
    Authorization: Apikey YOUR_API_KEY
    """
    # Verify API key
    api_key = authorization.replace("Apikey ", "").replace("Bearer ", "").strip()
    if not BankWebhookService.verify_sepay_webhook(api_key):
        raise HTTPException(status_code=401, detail="Invalid API key")

    payload = await request.json()

    # Resolve user
    user_id = await _resolve_user_from_bank(
        db,
        payload.get("accountNumber", ""),
        "sepay",
    )

    if not user_id:
        # Return success to prevent Sepay from retrying
        return APIResponse(data={"success": True}, message="Account not linked")

    service = BankWebhookService(db)
    results = await service.process_sepay_webhook(payload, user_id)

    created_count = sum(1 for r in results if r.get("status") == "created")

    return APIResponse(
        data={
            "success": True,
            "processed": len(results),
            "created": created_count,
            "transactions": results,
        },
        message=f"Đã xử lý {created_count} giao dịch mới từ Sepay",
    )


# ═══════════════════════════════════════════════════════════
#  WEBHOOK STATUS & MANAGEMENT
# ═══════════════════════════════════════════════════════════

@router.get("/status", response_model=APIResponse[dict])
async def webhook_status(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Kiểm tra trạng thái kết nối webhook của user.
    Trả về danh sách tài khoản ngân hàng đã liên kết và trạng thái webhook.
    """
    from sqlalchemy import select, func
    from app.models.bank_account import BankAccount
    from app.models.transaction import Transaction as TxModel

    # Get linked bank accounts
    result = await db.execute(
        select(BankAccount).where(BankAccount.user_id == current_user.id)
    )
    accounts = result.scalars().all()

    account_statuses = []
    for acc in accounts:
        # Count auto transactions from this account
        tx_count_result = await db.execute(
            select(func.count(TxModel.id)).where(
                TxModel.user_id == current_user.id,
                TxModel.source.in_(["casso", "sepay"]),
            )
        )
        tx_count = tx_count_result.scalar() or 0

        account_statuses.append({
            "id": str(acc.id),
            "bank_name": acc.bank_name,
            "bank_code": acc.bank_code,
            "account_number": f"****{acc.account_number[-4:]}" if acc.account_number and len(acc.account_number) > 4 else acc.account_number,
            "webhook_provider": acc.webhook_provider or "none",
            "is_active": acc.is_active if hasattr(acc, 'is_active') else True,
            "auto_transactions": tx_count,
        })

    return APIResponse(
        data={
            "accounts": account_statuses,
            "total_accounts": len(account_statuses),
            "webhook_url_casso": f"{settings.app_base_url}/api/v1/webhooks/casso",
            "webhook_url_sepay": f"{settings.app_base_url}/api/v1/webhooks/sepay",
            "setup_guide": {
                "casso": "https://my.casso.vn → Setting → Integration → Webhook",
                "sepay": "https://my.sepay.vn → Setting → Webhook → Add Webhook",
            },
        },
        message=f"Đã liên kết {len(account_statuses)} tài khoản",
    )


@router.post("/link-account", response_model=APIResponse[dict])
async def link_bank_account(
    bank_name: str,
    bank_code: str,
    account_number: str,
    webhook_provider: str = "casso",  # "casso" or "sepay"
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Liên kết tài khoản ngân hàng để nhận webhook tự động.

    Sau khi liên kết ở backend, user cần:
    1. Đăng nhập Casso/Sepay
    2. Cấu hình webhook URL trỏ về server
    """
    from sqlalchemy import select

    # Check duplicate
    existing = await db.execute(
        select(BankAccount).where(
            BankAccount.user_id == current_user.id,
            BankAccount.account_number == account_number,
        )
    )
    if existing.scalar_one_or_none():
        return APIResponse(
            success=False,
            message="Tài khoản này đã được liên kết",
            error_code="ACCOUNT_EXISTS",
        )

    account = BankAccount(
        user_id=current_user.id,
        bank_name=bank_name,
        bank_code=bank_code,
        account_number=account_number,
        webhook_provider=webhook_provider,
    )
    db.add(account)
    await db.commit()
    await db.refresh(account)

    return APIResponse(
        data={
            "account_id": str(account.id),
            "bank_name": bank_name,
            "account_number": f"****{account_number[-4:]}",
            "webhook_provider": webhook_provider,
            "next_steps": [
                f"Đăng nhập {webhook_provider.upper()}: {'https://my.casso.vn' if webhook_provider == 'casso' else 'https://my.sepay.vn'}",
                "Vào Setting → Integration (Casso) hoặc Webhook (Sepay)",
                f"Thêm Webhook URL: {settings.app_base_url}/api/v1/webhooks/{webhook_provider}",
                "Chọn tài khoản ngân hàng cần theo dõi",
                "Nhấn Test để kiểm tra kết nối",
            ],
        },
        message=f"Đã liên kết {bank_name} thành công! Hãy cấu hình webhook trên {webhook_provider.upper()}.",
    )


@router.post("/test", response_model=APIResponse[dict])
async def test_webhook(
    provider: str = "casso",
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Test webhook bằng dữ liệu mẫu.
    Tạo 1 giao dịch test để kiểm tra pipeline hoạt động đúng.
    """
    service = BankWebhookService(db)

    if provider == "sepay":
        test_payload = {
            "id": 99999,
            "gateway": "VCB - TEST",
            "transactionDate": "2024-10-24 14:30:00",
            "accountNumber": "0012345678",
            "transferType": "in",
            "transferAmount": 1000000,
            "accumulated": 50000000,
            "code": "TEST123",
            "content": "TEST Khach hang chuyen tien",
            "referenceCode": "FT-TEST-001",
            "description": "TEST Khach hang chuyen tien TEST123",
        }
        results = await service.process_sepay_webhook(test_payload, str(current_user.id))
    else:
        test_payload = {
            "error": 0,
            "data": [{
                "id": 99999,
                "tid": "FT-TEST-001",
                "description": "TEST Khach hang chuyen tien mua hang",
                "amount": 1500000,
                "cusum_balance": 50000000,
                "when": "2024-10-24 14:30:00",
                "bank_sub_acc_id": "0012345678",
                "subAccId": "VCB-0012345678",
                "bankName": "Vietcombank",
                "bankAbbreviation": "VCB",
            }],
        }
        results = await service.process_casso_webhook(test_payload, str(current_user.id))

    return APIResponse(
        data={"provider": provider, "results": results},
        message=f"Test webhook {provider.upper()} hoàn tất",
    )


# ═══════════════════════════════════════════════════════════
#  HELPER: Resolve User from Bank Account
# ═══════════════════════════════════════════════════════════

async def _resolve_user_from_bank(db: AsyncSession, account_number: str, provider: str) -> str | None:
    """Find user_id by bank account number."""
    from sqlalchemy import select
    from app.models.bank_account import BankAccount

    if not account_number:
        return None

    result = await db.execute(
        select(BankAccount).where(
            BankAccount.account_number == account_number,
            BankAccount.webhook_provider == provider,
        )
    )
    account = result.scalar_one_or_none()

    if account:
        return str(account.user_id)

    # Fallback: try matching last 4 digits
    result = await db.execute(
        select(BankAccount).where(
            BankAccount.account_number.endswith(account_number[-4:]) if len(account_number) >= 4 else BankAccount.account_number == account_number,
        )
    )
    account = result.scalar_one_or_none()
    return str(account.user_id) if account else None
