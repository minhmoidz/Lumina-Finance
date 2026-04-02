"""
Profile API — Business profile setup (onboarding) and management.

Endpoints:
  POST /profile/setup         Onboarding: khai báo ngành nghề lần đầu
  GET  /profile               Xem thông tin hộ kinh doanh
  PUT  /profile               Cập nhật thông tin hộ
  GET  /profile/industries    Danh sách ngành nghề + thuế suất (dropdown)
  GET  /profile/tax-rule      Chi tiết thuế suất đang áp dụng
"""
from typing import Optional
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_db, get_current_user
from app.models.user import User
from app.schemas.common import APIResponse
from app.services.profile_service import ProfileService

router = APIRouter(prefix="/profile", tags=["Business Profile"])


# ── Request Schemas ────────────────────────────────────────────────────────

class OnboardingSetupRequest(BaseModel):
    """Dữ liệu khai báo hộ kinh doanh lần đầu (Onboarding Step 2)."""
    business_name: str = Field(..., min_length=2, max_length=255, examples=["Quán Phở ABC"])
    industry_code: str = Field(..., examples=["56"], description="Mã ngành VSIC (xem GET /profile/industries)")
    tax_id: Optional[str] = Field(None, examples=["1234567890"], description="Mã số thuế (MST) - tuỳ chọn")
    id_number: Optional[str] = Field(None, examples=["001234567890"], description="CCCD chủ hộ - tuỳ chọn")
    address: Optional[str] = Field(None, examples=["123 Nguyễn Huệ"])
    city: Optional[str] = Field(None, examples=["Hồ Chí Minh"])
    district: Optional[str] = Field(None, examples=["Quận 1"])


class ProfileUpdateRequest(BaseModel):
    """Cập nhật thông tin hộ KD. Chỉ truyền field muốn thay đổi."""
    business_name: Optional[str] = Field(None, min_length=2, max_length=255)
    industry_code: Optional[str] = Field(None, description="Đổi ngành → tự động cập nhật thuế suất")
    tax_id: Optional[str] = None
    id_number: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    district: Optional[str] = None


# ── Endpoints ──────────────────────────────────────────────────────────────

@router.post("/setup", summary="Onboarding: Khai báo ngành nghề (lần đầu)")
async def setup_business_profile(
    data: OnboardingSetupRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    **Bước 2 của Onboarding** — Gọi sau khi user đã xem màn chào mừng.

    Tự động:
    - Tạo BusinessProfile
    - Lookup TaxRule phù hợp theo industry_code (TT40/2021)
    - Gán active_tax_rule vào profile
    - Set user.onboarding_completed = True

    Sau khi gọi API này: `GET /dashboard` sẽ trả `onboarding_completed: true`.
    """
    service = ProfileService(db)
    profile, tax_rule = await service.setup(current_user.id, data.model_dump())
    await db.commit()
    await db.refresh(profile)

    return APIResponse(
        success=True,
        message="Thiết lập hộ kinh doanh thành công! Chào mừng bạn đến với RevTax 🎉",
        data={
            "profile": {
                "id": profile.id,
                "business_name": profile.business_name,
                "industry_code": profile.industry_code,
                "industry_name": profile.industry_name,
                "city": profile.city,
            },
            "tax_rule": {
                "rule_name": tax_rule.rule_name if tax_rule else None,
                "vat_rate": float(tax_rule.vat_rate) if tax_rule else None,
                "pit_rate": float(tax_rule.pit_rate) if tax_rule else None,
                "vat_display": f"{float(tax_rule.vat_rate)*100:.0f}%" if tax_rule else None,
                "pit_display": f"{float(tax_rule.pit_rate)*100:.1f}%" if tax_rule else None,
                "tax_threshold": float(tax_rule.exempt_threshold) if tax_rule else None,
                "tax_threshold_display": f"{float(tax_rule.exempt_threshold)/1_000_000:.0f} triệu/năm" if tax_rule else None,
                "legal_reference": tax_rule.legal_reference if tax_rule else None,
            } if tax_rule else None,
            "next_step": "dashboard",
            "onboarding_completed": True,
        }
    )


@router.get("", summary="Xem thông tin hộ kinh doanh")
async def get_profile(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Trả thông tin đầy đủ của hộ KD + thuế suất đang áp dụng."""
    service = ProfileService(db)
    profile = await service.get_profile(current_user.id)
    rule = profile.active_tax_rule

    return APIResponse(
        success=True,
        data={
            "id": profile.id,
            "business_name": profile.business_name,
            "tax_id": profile.tax_id,
            "id_number": profile.id_number,
            "industry_code": profile.industry_code,
            "industry_name": profile.industry_name,
            "address": profile.address,
            "city": profile.city,
            "district": profile.district,
            "tax_threshold": float(profile.tax_threshold),
            "tier": profile.tier,
            "active_tax_rule": {
                "rule_code": rule.rule_code,
                "rule_name": rule.rule_name,
                "vat_rate": float(rule.vat_rate),
                "pit_rate": float(rule.pit_rate),
                "vat_display": f"{float(rule.vat_rate)*100:.0f}%",
                "pit_display": f"{float(rule.pit_rate)*100:.1f}%",
                "tax_threshold": float(rule.exempt_threshold),
                "legal_reference": rule.legal_reference,
            } if rule else None,
        }
    )


@router.put("", summary="Cập nhật thông tin hộ kinh doanh")
async def update_profile(
    data: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Cập nhật thông tin hộ KD. Chỉ truyền field muốn thay đổi.

    **Chú ý:** Nếu đổi `industry_code` → hệ thống tự động cập nhật `active_tax_rule`.
    Tất cả giao dịch THU tiếp theo sẽ dùng thuế suất mới.
    """
    service = ProfileService(db)
    update_data = {k: v for k, v in data.model_dump().items() if v is not None}
    profile = await service.update_profile(current_user.id, update_data)
    await db.commit()

    return APIResponse(
        success=True,
        message="Cập nhật thông tin hộ kinh doanh thành công",
        data={"industry_code": profile.industry_code, "industry_name": profile.industry_name},
    )


@router.get("/industries", summary="Danh sách ngành nghề + thuế suất")
async def get_industries(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Trả danh sách tất cả ngành nghề có thuế suất được hỗ trợ.
    App dùng để hiển thị **dropdown chọn ngành** trong màn Onboarding.

    Trả về:
    - `code`: Mã ngành VSIC
    - `name`: Tên ngành
    - `vat_display`: VAT rate (vd: "3%")
    - `pit_display`: TNCN rate (vd: "1.5%")
    - `tax_threshold_display`: Ngưỡng chịu thuế (vd: "100 triệu đồng/năm")
    """
    service = ProfileService(db)
    industries = await service.get_industries()
    return APIResponse(success=True, data={"industries": industries, "total": len(industries)})


@router.get("/tax-rule", summary="Chi tiết thuế suất đang áp dụng")
async def get_active_tax_rule(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Trả chi tiết thuế suất đang áp dụng cho hộ này.
    Bao gồm giải thích về ngưỡng chịu thuế và văn bản pháp lý.
    """
    service = ProfileService(db)
    rule_info = await service.get_active_tax_rule(current_user.id)
    return APIResponse(success=True, data=rule_info)
