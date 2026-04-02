"""
Seed Data — Bảng thuế suất theo TT 152/2025/TT-BTC & NĐ 68/2025/NĐ-CP.

Chạy: python -m app.utils.seed_data

Bảng này seed toàn bộ TaxRule cho 5 nhóm ngành × 4 bậc doanh thu (0-3).
Mỗi row = 1 ngành × 1 bậc × 1 phương pháp TNCN.

Bậc doanh thu:
  Level 0: DT ≤ 500M → Miễn thuế. Sổ S1a-HKD.
  Level 1: 500M < DT ≤ 3B → GTGT + TNCN (PP A hoặc B). Sổ S2a/S2b.
  Level 2: 3B < DT ≤ 50B → TNCN = (DT-CP) × 17%. Sổ S2b.
  Level 3: DT > 50B → TNCN = (DT-CP) × 20%. Sổ S2b.

Thuế suất ngành:
  ┌──────────────────────────────────┬──────────┬──────────┐
  │ Ngành                            │ GTGT (%) │ TNCN (%) │
  ├──────────────────────────────────┼──────────┼──────────┤
  │ Hàng hoá (goods)                 │ 1%       │ 0.5%     │
  │ Dịch vụ/XD không NVL (services)  │ 5%       │ 2.0%     │
  │ SX/VT/XD có NVL (manufacturing)  │ 3%       │ 1.5%     │
  │ Khác (other)                     │ 2%       │ 1.0%     │
  │ Cho thuê BĐS (real_estate)      │ 5%       │ 5.0%     │
  └──────────────────────────────────┴──────────┴──────────┘
"""
import asyncio
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal, engine, Base
from app.models.tax_rule import TaxRule, IndustryGroup, PITMethod, RevenueLevel


# ── Constants ──────────────────────────────────────────────────────
EFFECTIVE_DATE = date(2025, 7, 1)
LEGAL_REF_BASE = "TT 152/2025/TT-BTC & NĐ 68/2025/NĐ-CP"
EXEMPT = Decimal("500000000")             # 500M
L1_MAX = Decimal("3000000000")            # 3 tỷ
L2_MAX = Decimal("50000000000")           # 50 tỷ


def _make_rules_for_group(
    group: IndustryGroup,
    group_name: str,
    industry_code: str,  # Legacy VSIC code
    vat_rate: Decimal,
    pit_rate_a: Decimal,  # TNCN phương pháp A (trên DT)
) -> list[dict]:
    """
    Generate bộ TaxRule đầy đủ cho 1 nhóm ngành:
      - Level 0: Miễn thuế
      - Level 1 PP A: TNCN = (DT − 500M) × pit_rate
      - Level 1 PP B: TNCN = (DT − CP) × 15%
      - Level 2 PP B: TNCN = (DT − CP) × 17%
      - Level 3 PP B: TNCN = (DT − CP) × 20%
    """
    code = group.value.upper()
    rules = []

    # ── Level 0: Miễn thuế ──
    rules.append({
        "rule_name": f"{group_name} — Miễn thuế (DT ≤ 500M)",
        "rule_code": f"TT152_{code}_L0",
        "industry_code": industry_code,
        "industry_group": group,
        "industry_name": group_name,
        "revenue_level": RevenueLevel.LEVEL_0,
        "revenue_threshold_min": Decimal("0"),
        "revenue_threshold_max": EXEMPT,
        "vat_rate": Decimal("0"),
        "pit_rate": Decimal("0"),
        "pit_profit_rate": Decimal("0"),
        "pit_method": PITMethod.EXEMPT,
        "exempt_threshold": EXEMPT,
        "ledger_template": "S1a-HKD",
        "effective_date": EFFECTIVE_DATE,
        "legal_reference": f"{LEGAL_REF_BASE}, NĐ 68/2025 Đ4 — Miễn thuế DT ≤ 500M",
        "description": f"Miễn thuế cho {group_name} dưới ngưỡng 500M VNĐ/năm.",
        "version": 1,
    })

    # ── Level 1 PP A: Trên DT ──
    rules.append({
        "rule_name": f"{group_name} — Bậc 1 PP A (DT − 500M) × {pit_rate_a*100:.1f}%",
        "rule_code": f"TT152_{code}_L1_A",
        "industry_code": industry_code,
        "industry_group": group,
        "industry_name": group_name,
        "revenue_level": RevenueLevel.LEVEL_1,
        "revenue_threshold_min": EXEMPT,
        "revenue_threshold_max": L1_MAX,
        "vat_rate": vat_rate,
        "pit_rate": pit_rate_a,
        "pit_profit_rate": Decimal("0.15"),
        "pit_method": PITMethod.RATE_ON_REVENUE,
        "exempt_threshold": EXEMPT,
        "ledger_template": "S2a-HKD",
        "effective_date": EFFECTIVE_DATE,
        "legal_reference": f"{LEGAL_REF_BASE}, Đ10 K2 — PP A: (DT-500M)×{pit_rate_a*100:.1f}%",
        "description": f"Bậc 1 PP A: TNCN = (DT − 500M) × {pit_rate_a*100:.1f}%",
        "version": 1,
    })

    # ── Level 1 PP B: Trên lợi nhuận ──
    rules.append({
        "rule_name": f"{group_name} — Bậc 1 PP B (DT − CP) × 15%",
        "rule_code": f"TT152_{code}_L1_B",
        "industry_code": industry_code,
        "industry_group": group,
        "industry_name": group_name,
        "revenue_level": RevenueLevel.LEVEL_1,
        "revenue_threshold_min": EXEMPT,
        "revenue_threshold_max": L1_MAX,
        "vat_rate": vat_rate,
        "pit_rate": pit_rate_a,
        "pit_profit_rate": Decimal("0.15"),
        "pit_method": PITMethod.PROFIT_BASED,
        "exempt_threshold": EXEMPT,
        "ledger_template": "S2b-HKD",
        "effective_date": EFFECTIVE_DATE,
        "legal_reference": f"{LEGAL_REF_BASE}, Đ10 K3 — PP B: (DT-CP)×15%",
        "description": f"Bậc 1 PP B: TNCN = (DT − Chi phí) × 15%",
        "version": 1,
    })

    # ── Level 2 PP B: (DT − CP) × 17% ──
    rules.append({
        "rule_name": f"{group_name} — Bậc 2 (DT − CP) × 17%",
        "rule_code": f"TT152_{code}_L2",
        "industry_code": industry_code,
        "industry_group": group,
        "industry_name": group_name,
        "revenue_level": RevenueLevel.LEVEL_2,
        "revenue_threshold_min": L1_MAX,
        "revenue_threshold_max": L2_MAX,
        "vat_rate": vat_rate,
        "pit_rate": pit_rate_a,
        "pit_profit_rate": Decimal("0.17"),
        "pit_method": PITMethod.PROFIT_BASED,
        "exempt_threshold": EXEMPT,
        "ledger_template": "S2b-HKD",
        "effective_date": EFFECTIVE_DATE,
        "legal_reference": f"{LEGAL_REF_BASE}, Đ10 K4 — Bậc 2: (DT-CP)×17%",
        "description": f"Bậc 2: TNCN = (DT − Chi phí) × 17%",
        "version": 1,
    })

    # ── Level 3 PP B: (DT − CP) × 20% ──
    rules.append({
        "rule_name": f"{group_name} — Bậc 3 (DT − CP) × 20%",
        "rule_code": f"TT152_{code}_L3",
        "industry_code": industry_code,
        "industry_group": group,
        "industry_name": group_name,
        "revenue_level": RevenueLevel.LEVEL_3,
        "revenue_threshold_min": L2_MAX,
        "revenue_threshold_max": None,
        "vat_rate": vat_rate,
        "pit_rate": pit_rate_a,
        "pit_profit_rate": Decimal("0.20"),
        "pit_method": PITMethod.PROFIT_BASED,
        "exempt_threshold": EXEMPT,
        "ledger_template": "S2b-HKD",
        "effective_date": EFFECTIVE_DATE,
        "legal_reference": f"{LEGAL_REF_BASE}, Đ10 K5 — Bậc 3: (DT-CP)×20%",
        "description": f"Bậc 3: TNCN = (DT − Chi phí) × 20%",
        "version": 1,
    })

    return rules


# ── Generate toàn bộ TaxRules ─────────────────────────────────────
DEFAULT_TAX_RULES: list[dict] = []

# 1. Hàng hoá: VAT 1%, TNCN 0.5%
DEFAULT_TAX_RULES.extend(_make_rules_for_group(
    IndustryGroup.GOODS, "Phân phối, cung cấp hàng hoá",
    "goods", Decimal("0.01"), Decimal("0.005"),
))

# 2. Dịch vụ / XD không NVL: VAT 5%, TNCN 2%
DEFAULT_TAX_RULES.extend(_make_rules_for_group(
    IndustryGroup.SERVICES, "Dịch vụ, xây dựng không bao thầu NVL",
    "services", Decimal("0.05"), Decimal("0.02"),
))

# 3. Sản xuất / VT / XD có NVL: VAT 3%, TNCN 1.5%
DEFAULT_TAX_RULES.extend(_make_rules_for_group(
    IndustryGroup.MANUFACTURING, "Sản xuất, vận tải, xây dựng có NVL",
    "manufacturing", Decimal("0.03"), Decimal("0.015"),
))

# 4. Hoạt động khác: VAT 2%, TNCN 1%
DEFAULT_TAX_RULES.extend(_make_rules_for_group(
    IndustryGroup.OTHER, "Hoạt động kinh doanh khác",
    "other", Decimal("0.02"), Decimal("0.01"),
))

# 5. Cho thuê BĐS: VAT 5%, TNCN 5%
DEFAULT_TAX_RULES.extend(_make_rules_for_group(
    IndustryGroup.REAL_ESTATE_RENTAL, "Cho thuê bất động sản",
    "real_estate", Decimal("0.05"), Decimal("0.05"),
))


async def seed():
    """
    Insert TaxRules theo TT 152/2025/TT-BTC.
    Idempotent — chạy bao nhiêu lần cũng an toàn (skip nếu rule_code đã tồn tại).
    """
    print("\n🌱 RevTax Seed Data — TT 152/2025/TT-BTC\n")
    print(f"   Ngưỡng miễn thuế: {EXEMPT:,.0f} VNĐ/năm")
    print(f"   Bậc 1 max: {L1_MAX:,.0f} VNĐ/năm")
    print(f"   Bậc 2 max: {L2_MAX:,.0f} VNĐ/năm")
    print(f"   Hiệu lực từ: {EFFECTIVE_DATE}")
    print()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        print("  ✅ Database tables created/verified\n")

    async with AsyncSessionLocal() as db:
        created = 0
        skipped = 0

        for rule_data in DEFAULT_TAX_RULES:
            code = rule_data["rule_code"]
            existing = (await db.execute(
                select(TaxRule).where(TaxRule.rule_code == code)
            )).scalar_one_or_none()

            if existing is None:
                db.add(TaxRule(**rule_data))
                vat = rule_data["vat_rate"] * 100
                pit = rule_data["pit_rate"] * 100
                level = rule_data["revenue_level"].value
                method = rule_data["pit_method"].value
                print(
                    f"  ✅ [{code}] L{level} {method:20s} "
                    f"VAT {vat:4.1f}% PIT {pit:4.1f}% "
                    f"profit_rate={rule_data['pit_profit_rate']*100:.0f}%"
                )
                created += 1
            else:
                print(f"  ⏭️  [{code}] (đã tồn tại)")
                skipped += 1

        await db.commit()

    total = created + skipped
    print(f"\n🎉 Seed hoàn thành! Tạo mới: {created} | Bỏ qua: {skipped} | Tổng: {total}")
    print(f"   5 ngành × 5 rules/ngành = {5*5} rules expected")


if __name__ == "__main__":
    asyncio.run(seed())
