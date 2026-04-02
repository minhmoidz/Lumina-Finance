"""
Profile Service — Business profile setup, management, and industry/tax-rule lookup.
This is the core service linking User → BusinessProfile → TaxRule.
"""
from datetime import date
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger

from app.models.business_profile import BusinessProfile
from app.models.tax_rule import TaxRule
from app.models.user import User
from app.utils.industry import get_industry_name
from app.core.exceptions import BadRequestException, NotFoundException


class ProfileService:
    def __init__(self, db: AsyncSession):
        self.db = db

    # ─── Onboarding Setup ────────────────────────────────────────────
    async def setup(self, user_id: str, data: dict) -> tuple[BusinessProfile, TaxRule | None]:
        """
        Onboarding bước 2: khai báo ngành nghề và tạo BusinessProfile.
        1. Tạo BusinessProfile với thông tin hộ KD
        2. Auto-lookup TaxRule phù hợp theo industry_code
        3. Gán active_tax_rule_id vào profile
        4. Set user.onboarding_completed = True, onboarding_step = 2
        """
        # Không cho setup lần 2 nếu đã có profile
        existing = await self._get_profile_by_user(user_id)
        if existing:
            raise BadRequestException("Hộ kinh doanh đã được thiết lập. Dùng PUT /profile để cập nhật.")

        industry_code = data.get("industry_code", "99")
        industry_name = get_industry_name(industry_code)

        # Lookup TaxRule phù hợp
        tax_rule = await self._find_active_tax_rule(industry_code)

        profile = BusinessProfile(
            user_id=user_id,
            business_name=data["business_name"],
            industry_code=industry_code,
            industry_name=industry_name,
            tax_id=data.get("tax_id"),
            id_number=data.get("id_number"),
            address=data.get("address"),
            city=data.get("city"),
            district=data.get("district"),
            active_tax_rule_id=tax_rule.id if tax_rule else None,
            tax_threshold=float(tax_rule.exempt_threshold) if tax_rule else 500_000_000,
        )
        self.db.add(profile)

        # Mark user onboarding as completed
        user = await self.db.get(User, user_id)
        if user:
            user.onboarding_completed = True
            user.onboarding_step = 2

        await self.db.flush()
        logger.info(f"Business profile setup: user={user_id}, industry={industry_code}, rule={tax_rule.rule_code if tax_rule else 'none'}")
        return profile, tax_rule

    # ─── Get Profile ─────────────────────────────────────────────────
    async def get_profile(self, user_id: str) -> BusinessProfile:
        """Lấy BusinessProfile của user, kèm active_tax_rule đã eager-load."""
        profile = await self._get_profile_by_user(user_id)
        if not profile:
            raise NotFoundException("Chưa thiết lập hồ sơ hộ kinh doanh. Vui lòng hoàn thành onboarding.")
        return profile

    # ─── Update Profile ───────────────────────────────────────────────
    async def update_profile(self, user_id: str, data: dict) -> BusinessProfile:
        """Cập nhật thông tin hộ KD. Nếu đổi industry_code → tự động tìm lại TaxRule."""
        profile = await self.get_profile(user_id)

        # Cập nhật các field cơ bản
        if "business_name" in data:
            profile.business_name = data["business_name"]
        if "tax_id" in data:
            profile.tax_id = data["tax_id"]
        if "id_number" in data:
            profile.id_number = data["id_number"]
        if "address" in data:
            profile.address = data["address"]
        if "city" in data:
            profile.city = data["city"]
        if "district" in data:
            profile.district = data["district"]

        # Nếu đổi ngành nghề → tự động cập nhật TaxRule
        if "industry_code" in data and data["industry_code"] != profile.industry_code:
            new_code = data["industry_code"]
            profile.industry_code = new_code
            profile.industry_name = get_industry_name(new_code)
            tax_rule = await self._find_active_tax_rule(new_code)
            profile.active_tax_rule_id = tax_rule.id if tax_rule else None
            if tax_rule:
                profile.tax_threshold = float(tax_rule.exempt_threshold)
            logger.info(f"Industry changed: user={user_id}, new_code={new_code}, rule={tax_rule.rule_code if tax_rule else 'none'}")

        await self.db.flush()
        return profile

    # ─── Industries List ──────────────────────────────────────────────
    async def get_industries(self) -> list[dict]:
        """
        Trả danh sách ngành nghề + thuế suất → App hiển thị dropdown cho user chọn.
        Chỉ trả các ngành có TaxRule đang active.
        """
        result = await self.db.execute(
            select(TaxRule)
            .where(TaxRule.is_active == True)
            .order_by(TaxRule.industry_code)
        )
        rules = result.scalars().all()

        return [
            {
                "code": r.industry_code,
                "name": r.industry_name,
                "vat_rate": float(r.vat_rate),
                "pit_rate": float(r.pit_rate),
                "vat_display": f"{float(r.vat_rate)*100:.0f}%",
                "pit_display": f"{float(r.pit_rate)*100:.1f}%",
                "tax_threshold": float(r.exempt_threshold),
                "tax_threshold_display": f"{float(r.exempt_threshold)/1_000_000:.0f} triệu đồng/năm",
                "rule_name": r.rule_name,
                "legal_reference": r.legal_reference,
            }
            for r in rules
        ]

    # ─── Active Tax Rule ──────────────────────────────────────────────
    async def get_active_tax_rule(self, user_id: str) -> dict:
        """Chi tiết thuế suất đang áp dụng cho hộ này."""
        profile = await self.get_profile(user_id)
        rule = profile.active_tax_rule

        if not rule:
            return {
                "has_rule": False,
                "message": "Chưa có thuế suất được áp dụng. Vui lòng kiểm tra ngành nghề.",
            }

        annual_threshold = float(rule.exempt_threshold)
        return {
            "has_rule": True,
            "rule_code": rule.rule_code,
            "rule_name": rule.rule_name,
            "industry_code": rule.industry_code,
            "industry_name": rule.industry_name,
            "vat_rate": float(rule.vat_rate),
            "pit_rate": float(rule.pit_rate),
            "vat_display": f"{float(rule.vat_rate)*100:.0f}%",
            "pit_display": f"{float(rule.pit_rate)*100:.1f}%",
            "tax_threshold": annual_threshold,
            "tax_threshold_display": f"{annual_threshold/1_000_000:.0f} triệu đồng/năm",
            "effective_date": rule.effective_date.isoformat(),
            "legal_reference": rule.legal_reference,
            "description": rule.description,
            "note": (
                f"Hộ KD dưới {annual_threshold/1_000_000:.0f} triệu/năm được miễn thuế. "
                f"Trên ngưỡng: VAT {float(rule.vat_rate)*100:.0f}% + TNCN {float(rule.pit_rate)*100:.1f}%."
            ),
        }

    # ─── Internals ────────────────────────────────────────────────────
    async def _get_profile_by_user(self, user_id: str) -> BusinessProfile | None:
        result = await self.db.execute(
            select(BusinessProfile).where(BusinessProfile.user_id == user_id)
        )
        return result.scalar_one_or_none()

    async def _find_active_tax_rule(self, industry_code: str) -> TaxRule | None:
        """
        Tìm TaxRule đang active cho industry_code.
        Ưu tiên: đúng ngành → fallback về "99" (ngành khác) nếu không tìm thấy.
        """
        today = date.today()
        result = await self.db.execute(
            select(TaxRule).where(
                TaxRule.industry_code == industry_code,
                TaxRule.is_active == True,
                TaxRule.effective_date <= today,
            ).order_by(TaxRule.effective_date.desc()).limit(1)
        )
        rule = result.scalar_one_or_none()

        if not rule:
            # Fallback: tìm rule "99" (hoạt động khác)
            fallback = await self.db.execute(
                select(TaxRule).where(
                    TaxRule.industry_code == "99",
                    TaxRule.is_active == True,
                )
            )
            rule = fallback.scalar_one_or_none()
            if rule:
                logger.warning(f"No TaxRule for industry_code={industry_code}, falling back to '99'")

        return rule
