"""
Alembic seed script — Insert default tax rules into the database.
Run: python -m app.utils.seed_data
"""
import asyncio
from datetime import date
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import AsyncSessionLocal, engine, Base
from app.models.tax_rule import TaxRule


DEFAULT_TAX_RULES = [
    {
        "rule_name": "HKD - Dịch vụ ăn uống",
        "rule_code": "HKD_FOOD_56",
        "industry_code": "56",
        "industry_name": "Dịch vụ ăn uống",
        "vat_rate": 0.01,
        "pit_rate": 0.005,
        "revenue_threshold": 100_000_000,
        "effective_date": date(2021, 8, 1),
        "legal_reference": "Thông tư 40/2021/TT-BTC",
        "description": "Thuế suất GTGT 1%, TNCN 0.5% cho nhóm ngành dịch vụ ăn uống",
    },
    {
        "rule_name": "HKD - Phân phối, cung cấp hàng hóa",
        "rule_code": "HKD_RETAIL_47",
        "industry_code": "47",
        "industry_name": "Bán lẻ hàng hóa",
        "vat_rate": 0.01,
        "pit_rate": 0.005,
        "revenue_threshold": 100_000_000,
        "effective_date": date(2021, 8, 1),
        "legal_reference": "Thông tư 40/2021/TT-BTC",
        "description": "Thuế suất GTGT 1%, TNCN 0.5% cho nhóm ngành bán lẻ",
    },
    {
        "rule_name": "HKD - Sản xuất, vận tải, dịch vụ có gắn với hàng hóa",
        "rule_code": "HKD_MANUFACTURING_10",
        "industry_code": "10",
        "industry_name": "Sản xuất chế biến",
        "vat_rate": 0.03,
        "pit_rate": 0.015,
        "revenue_threshold": 100_000_000,
        "effective_date": date(2021, 8, 1),
        "legal_reference": "Thông tư 40/2021/TT-BTC",
        "description": "Thuế suất GTGT 3%, TNCN 1.5% cho nhóm ngành sản xuất",
    },
    {
        "rule_name": "HKD - Dịch vụ, xây dựng không bao thầu NVL",
        "rule_code": "HKD_SERVICE_62",
        "industry_code": "62",
        "industry_name": "Dịch vụ công nghệ",
        "vat_rate": 0.05,
        "pit_rate": 0.02,
        "revenue_threshold": 100_000_000,
        "effective_date": date(2021, 8, 1),
        "legal_reference": "Thông tư 40/2021/TT-BTC",
        "description": "Thuế suất GTGT 5%, TNCN 2% cho nhóm ngành dịch vụ",
    },
    {
        "rule_name": "HKD - Hoạt động kinh doanh khác",
        "rule_code": "HKD_OTHER_99",
        "industry_code": "99",
        "industry_name": "Hoạt động kinh doanh khác",
        "vat_rate": 0.02,
        "pit_rate": 0.01,
        "revenue_threshold": 100_000_000,
        "effective_date": date(2021, 8, 1),
        "legal_reference": "Thông tư 40/2021/TT-BTC",
        "description": "Thuế suất mặc định cho các ngành nghề khác",
    },
]


async def seed():
    """Insert default tax rules if they don't exist."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with AsyncSessionLocal() as db:
        for rule_data in DEFAULT_TAX_RULES:
            from sqlalchemy import select
            existing = await db.execute(
                select(TaxRule).where(TaxRule.rule_code == rule_data["rule_code"])
            )
            if existing.scalar_one_or_none() is None:
                rule = TaxRule(**rule_data)
                db.add(rule)
                print(f"  ✅ Created rule: {rule_data['rule_code']}")
            else:
                print(f"  ⏭️  Skipped (exists): {rule_data['rule_code']}")

        await db.commit()
    print("\n🌱 Seed completed!")


if __name__ == "__main__":
    asyncio.run(seed())
