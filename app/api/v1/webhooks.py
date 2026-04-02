"""
Bank Webhook API — Receive real-time bank transaction notifications.

Endpoints:
  POST /webhooks/casso        — Casso webhook receiver
  POST /webhooks/sepay        — Sepay webhook receiver
  GET  /webhooks/status       — Connection status (auth required)
  POST /webhooks/link-account — Link a bank account
  POST /webhooks/test         — Test webhook manually (auth required)
"""
import httpx
from fastapi import APIRouter, Depends, Request, Header, HTTPException
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.config import get_settings
from app.schemas.common import APIResponse
from app.services.bank_webhook_service import BankWebhookService
from app.models.user import User
from app.models.bank_account import BankAccount
from app.models.transaction import Transaction as TxModel

router = APIRouter(prefix="/webhooks", tags=["Bank Webhooks"])

settings = get_settings()


# ── Casso Webhook ─────────────────────────────────────────────────

@router.post("/casso", response_model=APIResponse[dict])
async def casso_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
    x_casso_signature: str = Header(default="", alias="X-Casso-Signature"),
):
    """
    Nhận webhook từ Casso khi có giao dịch ngân hàng mới.
    Flow: Bank → Casso → Webhook → RevTax Backend → Auto-classify
    """
    body = await request.body()
    payload = await request.json()

    if not BankWebhookService.verify_casso_webhook(body, x_casso_signature):
        raise HTTPException(status_code=401, detail="Invalid webhook signature")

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


# ── Sepay Webhook ─────────────────────────────────────────────────

@router.post("/sepay", response_model=APIResponse[dict])
async def sepay_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
    authorization: str = Header(default=""),
):
    """
    Nhận webhook từ Sepay khi có giao dịch ngân hàng mới.
    Authorization: Apikey YOUR_API_KEY
    """
    api_key = authorization.replace("Apikey ", "").replace("Bearer ", "").strip()
    if not BankWebhookService.verify_sepay_webhook(api_key):
        raise HTTPException(status_code=401, detail="Invalid API key")

    payload = await request.json()

    user_id = await _resolve_user_from_bank(
        db,
        payload.get("accountNumber", ""),
        "sepay",
    )

    if not user_id:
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


# ── Webhook Status ────────────────────────────────────────────────

@router.get("/status", response_model=APIResponse[dict])
async def webhook_status(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Kiểm tra trạng thái kết nối webhook — danh sách tài khoản đã liên kết."""
    result = await db.execute(
        select(BankAccount).where(BankAccount.user_id == current_user.id)
    )
    accounts = result.scalars().all()

    account_statuses = []
    for acc in accounts:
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
            "is_active": acc.is_active if hasattr(acc, "is_active") else True,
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


# ── Link Bank Account ─────────────────────────────────────────────

@router.post("/link-account", response_model=APIResponse[dict])
async def link_bank_account(
    bank_name: str,
    bank_code: str,
    account_number: str,
    account_name: str = "Chủ tài khoản",
    webhook_provider: str = "sepay",
    sepay_token: str = "",
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Liên kết tài khoản ngân hàng để nhận webhook tự động."""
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
        account_name=account_name,
        webhook_provider=webhook_provider,
    )
    db.add(account)
    await db.commit()
    await db.refresh(account)

    auto_setup = None
    if sepay_token and webhook_provider == "sepay":
        auto_setup = await _auto_register_sepay_webhook(sepay_token, account_number)

    webhook_url = f"{settings.app_base_url}/api/v1/webhooks/sepay"
    return APIResponse(
        data={
            "account_id": str(account.id),
            "bank_name": bank_name,
            "account_number": f"****{account_number[-4:]}",
            "webhook_provider": webhook_provider,
            "webhook_url": webhook_url,
            "api_key": settings.sepay_api_key,
            "auto_setup": auto_setup,
            "manual_steps": None if (auto_setup and auto_setup.get("success")) else [
                "1. Đăng nhập https://my.sepay.vn",
                "2. Vào Cài đặt → Webhook → Thêm webhook",
                f"3. URL: {webhook_url}",
                "4. Content-type: application/json",
                f"5. API Key: {settings.sepay_api_key}",
                "6. Chọn tài khoản ngân hàng và kích hoạt",
            ],
        },
        message=f"Đã liên kết {bank_name}!" + (
            " Webhook SePay đã tự động cài đặt!"
            if auto_setup and auto_setup.get("success")
            else " Vui lòng cài đặt webhook theo hướng dẫn."
        ),
    )


# ── Auto Setup (SePay Token → tự động liên kết + webhook) ────────

@router.post("/auto-setup", response_model=APIResponse[dict])
async def auto_setup_sepay(
    sepay_token: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Tự động thiết lập SePay từ API Token.
    Flow:
      1. Gọi SePay API lấy danh sách tài khoản ngân hàng
      2. Liên kết tất cả TK vào RevTax
      3. Tự động đăng ký webhook cho mỗi TK
    User chỉ cần nhập SePay Token → xong tất cả.
    """
    webhook_url = f"{settings.app_base_url}/api/v1/webhooks/sepay"
    linked_accounts = []
    errors = []

    try:
        # ─── Step 1: Lấy danh sách bank accounts từ SePay ────────
        async with httpx.AsyncClient(timeout=15) as client:
            acc_resp = await client.get(
                "https://my.sepay.vn/userapi/transactions/list",
                headers={"Authorization": f"Bearer {sepay_token}"},
                params={"limit": 1},  # chỉ cần verify token
            )

            # Nếu gọi transactions không được, thử gọi company info
            if acc_resp.status_code == 401:
                return APIResponse(
                    success=False,
                    message="SePay Token không hợp lệ. Vui lòng kiểm tra lại.",
                    error_code="INVALID_TOKEN",
                )

            # Lấy danh sách bank accounts
            bank_resp = await client.get(
                "https://my.sepay.vn/userapi/bankaccounts/list",
                headers={"Authorization": f"Bearer {sepay_token}"},
            )

            if bank_resp.status_code != 200:
                return APIResponse(
                    success=False,
                    message=f"Không thể lấy danh sách tài khoản từ SePay (HTTP {bank_resp.status_code}). "
                            "Hãy chắc chắn bạn đã thêm tài khoản ngân hàng trên SePay.",
                    error_code="SEPAY_API_ERROR",
                )

            bank_data = bank_resp.json()
            accounts = bank_data.get("bankaccounts", [])

            if not accounts:
                return APIResponse(
                    success=False,
                    message="Không tìm thấy tài khoản ngân hàng nào trên SePay. "
                            "Vui lòng vào my.sepay.vn → Quản lý tài khoản → Thêm tài khoản ngân hàng trước.",
                    error_code="NO_ACCOUNTS",
                )

            # ─── Step 2: Liên kết từng TK vào RevTax ─────────────
            for acc in accounts:
                acc_number = str(acc.get("account_number", ""))
                bank_name = acc.get("bank_full_name", "") or acc.get("bank_short_name", "Ngân hàng")
                bank_code = (acc.get("bank_short_name", "") or "BANK").upper()
                acc_name = acc.get("account_holder_name", "Chủ tài khoản")
                sepay_bank_id = acc.get("id")

                if not acc_number:
                    continue

                # Kiểm tra đã liên kết chưa
                existing = await db.execute(
                    select(BankAccount).where(
                        BankAccount.user_id == current_user.id,
                        BankAccount.account_number == acc_number,
                    )
                )
                if existing.scalar_one_or_none():
                    linked_accounts.append({
                        "bank_name": bank_name,
                        "bank_code": bank_code,
                        "account_number": f"****{acc_number[-4:]}" if len(acc_number) > 4 else acc_number,
                        "status": "already_linked",
                        "webhook": "skipped",
                    })
                    continue

                # Tạo BankAccount mới
                bank_account = BankAccount(
                    user_id=current_user.id,
                    bank_name=bank_name,
                    bank_code=bank_code,
                    account_number=acc_number,
                    account_name=acc_name,
                    webhook_provider="sepay",
                )
                db.add(bank_account)

                # ─── Step 3: Đăng ký webhook cho TK này ──────────
                wh_result = {"success": False, "error": "not attempted"}
                if sepay_bank_id:
                    try:
                        wh_resp = await client.post(
                            "https://my.sepay.vn/userapi/webhooks/add",
                            headers={
                                "Authorization": f"Bearer {sepay_token}",
                                "Content-Type": "application/json",
                            },
                            json={
                                "webhook_url": webhook_url,
                                "bank_account_id": sepay_bank_id,
                                "content_type": "application/json",
                                "apikey": settings.sepay_api_key,
                                "status": "1",
                            },
                        )
                        if wh_resp.status_code in (200, 201):
                            wh_result = {"success": True}
                        else:
                            # Thử endpoint khác
                            wh_resp2 = await client.post(
                                "https://my.sepay.vn/userapi/transactions/webhook",
                                headers={
                                    "Authorization": f"Bearer {sepay_token}",
                                    "Content-Type": "application/json",
                                },
                                json={
                                    "webhook_url": webhook_url,
                                    "bank_account_id": sepay_bank_id,
                                    "content_type": "application/json",
                                    "apikey": settings.sepay_api_key,
                                    "status": "1",
                                },
                            )
                            if wh_resp2.status_code in (200, 201):
                                wh_result = {"success": True}
                            else:
                                wh_result = {
                                    "success": False,
                                    "error": f"HTTP {wh_resp2.status_code}",
                                }
                    except Exception as e:
                        wh_result = {"success": False, "error": str(e)}

                linked_accounts.append({
                    "bank_name": bank_name,
                    "bank_code": bank_code,
                    "account_number": f"****{acc_number[-4:]}" if len(acc_number) > 4 else acc_number,
                    "account_name": acc_name,
                    "status": "linked",
                    "webhook": "registered" if wh_result.get("success") else "manual_needed",
                    "webhook_error": wh_result.get("error") if not wh_result.get("success") else None,
                })

            await db.commit()

    except httpx.TimeoutException:
        return APIResponse(
            success=False,
            message="Kết nối tới SePay bị timeout. Vui lòng thử lại.",
            error_code="TIMEOUT",
        )
    except Exception as e:
        return APIResponse(
            success=False,
            message=f"Lỗi: {str(e)}",
            error_code="UNKNOWN_ERROR",
        )

    # Tổng kết
    new_count = sum(1 for a in linked_accounts if a["status"] == "linked")
    webhook_ok = sum(1 for a in linked_accounts if a.get("webhook") == "registered")
    needs_manual = [a for a in linked_accounts if a.get("webhook") == "manual_needed"]

    return APIResponse(
        data={
            "total_found": len(linked_accounts),
            "new_linked": new_count,
            "webhooks_registered": webhook_ok,
            "accounts": linked_accounts,
            "webhook_url": webhook_url,
            "api_key_for_manual": settings.sepay_api_key if needs_manual else None,
            "manual_steps": [
                "1. Đăng nhập https://my.sepay.vn",
                "2. Vào Cài đặt → Webhook → Thêm webhook",
                f"3. URL: {webhook_url}",
                "4. Content-type: application/json",
                f"5. API Key: {settings.sepay_api_key}",
                "6. Chọn tài khoản ngân hàng và kích hoạt",
            ] if needs_manual else None,
        },
        message=(
            f"✅ Đã liên kết {new_count} tài khoản, {webhook_ok} webhook tự động!"
            if webhook_ok > 0
            else f"Đã liên kết {new_count} tài khoản. Cần cài webhook thủ công trên SePay."
        ),
    )


# ── Test Webhook ──────────────────────────────────────────────────

@router.post("/test", response_model=APIResponse[dict])
async def test_webhook(
    provider: str = "casso",
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Test webhook bằng dữ liệu mẫu — kiểm tra pipeline hoạt động đúng."""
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


# ── Toggle Account Active/Inactive ──────────────────────────────

@router.put("/accounts/{account_id}/toggle", response_model=APIResponse[dict])
async def toggle_account(
    account_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Bật/tắt theo dõi tài khoản ngân hàng."""
    result = await db.execute(
        select(BankAccount).where(
            BankAccount.id == account_id,
            BankAccount.user_id == current_user.id,
        )
    )
    account = result.scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản")

    account.is_active = not account.is_active
    await db.commit()
    await db.refresh(account)

    status_text = "kích hoạt" if account.is_active else "tạm ngưng"
    return APIResponse(
        data={
            "id": str(account.id),
            "bank_name": account.bank_name,
            "is_active": account.is_active,
        },
        message=f"Đã {status_text} {account.bank_name}",
    )


# ── Update Account Info ──────────────────────────────────────────

@router.put("/accounts/{account_id}", response_model=APIResponse[dict])
async def update_account(
    account_id: str,
    bank_name: str = "",
    bank_code: str = "",
    account_name: str = "",
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Cập nhật thông tin tài khoản ngân hàng đã liên kết."""
    result = await db.execute(
        select(BankAccount).where(
            BankAccount.id == account_id,
            BankAccount.user_id == current_user.id,
        )
    )
    account = result.scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản")

    if bank_name:
        account.bank_name = bank_name
    if bank_code:
        account.bank_code = bank_code.upper()
    if account_name:
        account.account_name = account_name

    await db.commit()
    await db.refresh(account)

    return APIResponse(
        data={
            "id": str(account.id),
            "bank_name": account.bank_name,
            "bank_code": account.bank_code,
            "account_name": account.account_name,
            "account_number": account.masked_number,
        },
        message=f"Đã cập nhật {account.bank_name}",
    )


# ── Delete / Unlink Account ─────────────────────────────────────

@router.delete("/accounts/{account_id}", response_model=APIResponse[dict])
async def delete_account(
    account_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Hủy liên kết tài khoản ngân hàng (xóa khỏi hệ thống)."""
    result = await db.execute(
        select(BankAccount).where(
            BankAccount.id == account_id,
            BankAccount.user_id == current_user.id,
        )
    )
    account = result.scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản")

    bank_name = account.bank_name
    masked = account.masked_number

    await db.delete(account)
    await db.commit()

    return APIResponse(
        data={"deleted_bank": bank_name, "deleted_number": masked},
        message=f"Đã hủy liên kết {bank_name} ({masked})",
    )


# ── Helpers ───────────────────────────────────────────────────────

async def _auto_register_sepay_webhook(sepay_token: str, account_number: str) -> dict:
    """Tự động đăng ký webhook lên SePay API bằng token của user."""
    webhook_url = f"{settings.app_base_url}/api/v1/webhooks/sepay"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            acc_resp = await client.get(
                "https://my.sepay.vn/userapi/bankaccounts/list",
                headers={"Authorization": f"Bearer {sepay_token}"},
            )
            if acc_resp.status_code != 200:
                return {"success": False, "error": f"Lỗi xác thực SePay token ({acc_resp.status_code})"}

            accounts = acc_resp.json().get("bankaccounts", [])
            matched = next(
                (a for a in accounts if account_number in str(a.get("account_number", ""))),
                None,
            )
            if not matched:
                return {"success": False, "error": f"Không tìm thấy TK {account_number} trong SePay"}

            wh_resp = await client.post(
                "https://my.sepay.vn/userapi/transactions/webhook",
                headers={"Authorization": f"Bearer {sepay_token}", "Content-Type": "application/json"},
                json={
                    "webhook_url": webhook_url,
                    "bank_account_id": matched.get("id"),
                    "content_type": "application/json",
                    "apikey": settings.sepay_api_key,
                    "status": "1",
                },
            )
            if wh_resp.status_code in (200, 201):
                return {"success": True, "message": "✅ Webhook đăng ký tự động thành công"}
            return {"success": False, "error": f"SePay lỗi {wh_resp.status_code}: {wh_resp.text[:150]}"}
    except Exception as e:
        return {"success": False, "error": str(e)}


async def _resolve_user_from_bank(db: AsyncSession, account_number: str, provider: str) -> str | None:
    """Tìm user_id từ số tài khoản ngân hàng."""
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

    # Fallback: khớp 4 số cuối
    if len(account_number) >= 4:
        result = await db.execute(
            select(BankAccount).where(
                BankAccount.account_number.endswith(account_number[-4:])
            )
        )
        account = result.scalar_one_or_none()
        return str(account.user_id) if account else None

    return None
