"""
╔══════════════════════════════════════════════════════════════╗
║  TAX ENGINE TESTS — TT 152/2025/TT-BTC                      ║
║  Target: ≥80% coverage on TaxEngineService                   ║
╚══════════════════════════════════════════════════════════════╝

Tests cover:
  1. TaxRule.is_valid_on() date validation
  2. TaxRule.revenue_in_range() threshold checking
  3. TaxEngineService.determine_revenue_level() static method
  4. TaxEngineService.get_required_ledger() static method
  5. TaxEngineService.calculate() legacy compatibility
  6. TaxEngineService.estimate() legacy compatibility
  7. ClassificationService rule-based classification
"""
import pytest
from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

from app.services.tax_engine import TaxEngineService, THRESHOLD_EXEMPT
from app.models.tax_rule import TaxRule, IndustryGroup, PITMethod, RevenueLevel
from app.models.tax_calculation import TaxCalculation, CalculationStatus
from app.core.exceptions import TaxRuleNotFoundException


# ─── Test: TaxRule.is_valid_on ────────────────────────────

class TestTaxRuleValidity:
    """Test the TaxRule.is_valid_on() method directly."""

    def test_valid_rule_within_range(self, sample_tax_rule_food):
        """Rule effective from 2025-07-01, no expiry → valid today."""
        assert sample_tax_rule_food.is_valid_on(date(2025, 10, 15)) is True

    def test_valid_rule_on_effective_date(self, sample_tax_rule_food):
        """Rule should be valid ON its effective date."""
        assert sample_tax_rule_food.is_valid_on(date(2025, 7, 1)) is True

    def test_invalid_before_effective_date(self, sample_tax_rule_food):
        """Rule should NOT be valid before effective date."""
        assert sample_tax_rule_food.is_valid_on(date(2025, 6, 30)) is False

    def test_expired_rule_after_expiry(self, sample_tax_rule_expired):
        """Expired rule should NOT be valid after expiry date."""
        assert sample_tax_rule_expired.is_valid_on(date(2021, 8, 1)) is False

    def test_expired_rule_within_range(self, sample_tax_rule_expired):
        """Expired rule should be valid within its date range."""
        assert sample_tax_rule_expired.is_valid_on(date(2020, 6, 15)) is True

    def test_expired_rule_on_expiry_date(self, sample_tax_rule_expired):
        """Rule should be valid ON its expiry date."""
        assert sample_tax_rule_expired.is_valid_on(date(2021, 7, 31)) is True

    def test_inactive_rule(self, sample_tax_rule_food):
        """Inactive rule should NOT be valid regardless of dates."""
        sample_tax_rule_food.is_active = False
        assert sample_tax_rule_food.is_valid_on(date(2025, 10, 15)) is False


# ─── Test: TaxRule.revenue_in_range ──────────────────────

class TestTaxRuleRevenueRange:
    """Test the TaxRule.revenue_in_range() method."""

    def test_revenue_within_range(self, sample_tax_rule_food):
        """Revenue between thresholds should be in range."""
        assert sample_tax_rule_food.revenue_in_range(Decimal("1000000000")) is True

    def test_revenue_below_min(self, sample_tax_rule_food):
        """Revenue below min threshold should NOT be in range."""
        assert sample_tax_rule_food.revenue_in_range(Decimal("100000000")) is False

    def test_revenue_above_max(self, sample_tax_rule_food):
        """Revenue above max threshold should NOT be in range."""
        assert sample_tax_rule_food.revenue_in_range(Decimal("5000000000")) is False

    def test_revenue_at_min_boundary(self, sample_tax_rule_food):
        """Revenue exactly at min should be in range (inclusive)."""
        assert sample_tax_rule_food.revenue_in_range(Decimal("500000000")) is True

    def test_revenue_at_max_boundary(self, sample_tax_rule_food):
        """Revenue exactly at max should be in range (inclusive)."""
        assert sample_tax_rule_food.revenue_in_range(Decimal("3000000000")) is True


# ─── Test: TaxEngineService.determine_revenue_level ──────

class TestDetermineRevenueLevel:
    """Test static method for determining revenue level (TT 152/2025)."""

    def test_level_0_exempt(self):
        """DT ≤ 500M → Level 0 (miễn thuế)."""
        assert TaxEngineService.determine_revenue_level(Decimal("0")) == RevenueLevel.LEVEL_0
        assert TaxEngineService.determine_revenue_level(Decimal("500000000")) == RevenueLevel.LEVEL_0
        assert TaxEngineService.determine_revenue_level(Decimal("499999999")) == RevenueLevel.LEVEL_0

    def test_level_1(self):
        """500M < DT ≤ 3B → Level 1."""
        assert TaxEngineService.determine_revenue_level(Decimal("500000001")) == RevenueLevel.LEVEL_1
        assert TaxEngineService.determine_revenue_level(Decimal("1000000000")) == RevenueLevel.LEVEL_1
        assert TaxEngineService.determine_revenue_level(Decimal("3000000000")) == RevenueLevel.LEVEL_1

    def test_level_2(self):
        """3B < DT ≤ 50B → Level 2."""
        assert TaxEngineService.determine_revenue_level(Decimal("3000000001")) == RevenueLevel.LEVEL_2
        assert TaxEngineService.determine_revenue_level(Decimal("50000000000")) == RevenueLevel.LEVEL_2

    def test_level_3(self):
        """DT > 50B → Level 3."""
        assert TaxEngineService.determine_revenue_level(Decimal("50000000001")) == RevenueLevel.LEVEL_3
        assert TaxEngineService.determine_revenue_level(Decimal("100000000000")) == RevenueLevel.LEVEL_3


# ─── Test: TaxEngineService.get_required_ledger ──────────

class TestGetRequiredLedger:
    """Test ledger template selection (TT 152/2025, Phụ lục II)."""

    def test_level_0_s1a(self):
        """DT ≤ 500M → S1a-HKD."""
        assert TaxEngineService.get_required_ledger(Decimal("400000000")) == "S1a-HKD"

    def test_level_1_method_a_s2a(self):
        """Level 1 + PP A → S2a-HKD."""
        ledger = TaxEngineService.get_required_ledger(
            Decimal("1000000000"), PITMethod.RATE_ON_REVENUE,
        )
        assert ledger == "S2a-HKD"

    def test_level_1_method_b_s2b(self):
        """Level 1 + PP B → S2b-HKD."""
        ledger = TaxEngineService.get_required_ledger(
            Decimal("1000000000"), PITMethod.PROFIT_BASED,
        )
        assert ledger == "S2b-HKD"

    def test_level_2_forced_s2b(self):
        """Level 2 → always S2b-HKD (forced PP B)."""
        assert TaxEngineService.get_required_ledger(Decimal("10000000000")) == "S2b-HKD"

    def test_level_3_forced_s2b(self):
        """Level 3 → always S2b-HKD (forced PP B)."""
        assert TaxEngineService.get_required_ledger(Decimal("60000000000")) == "S2b-HKD"


# ─── Test: TaxEngineService.estimate (legacy) ────────────

class TestLegacyEstimate:
    """Test the legacy estimate() method for backward compatibility."""

    @pytest.mark.asyncio
    async def test_estimate_returns_dict(self, mock_db, sample_tax_rule_food):
        """Estimation should return a dict (not a DB object)."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = sample_tax_rule_food
        mock_db.execute = AsyncMock(return_value=mock_result)

        engine = TaxEngineService(mock_db)
        result = await engine.estimate(Decimal("850000000"), "manufacturing")

        assert isinstance(result, dict)
        assert "vat_amount" in result
        assert "pit_amount" in result
        assert "total_tax" in result
        assert "rule_code" in result
        assert "revenue_level" in result
        assert "ledger_template" in result

    @pytest.mark.asyncio
    async def test_estimate_exempt_level(self, mock_db, sample_tax_rule_food):
        """Revenue ≤ 500M should show Level 0 (exempt)."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = sample_tax_rule_food
        mock_db.execute = AsyncMock(return_value=mock_result)

        engine = TaxEngineService(mock_db)
        result = await engine.estimate(Decimal("400000000"), "manufacturing")

        assert result["revenue_level"] == RevenueLevel.LEVEL_0.value
        assert result["is_exempt"] is True

    @pytest.mark.asyncio
    async def test_estimate_does_not_persist(self, mock_db, sample_tax_rule_food):
        """Estimation should NOT write anything to the database."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = sample_tax_rule_food
        mock_db.execute = AsyncMock(return_value=mock_result)

        engine = TaxEngineService(mock_db)
        await engine.estimate(Decimal("850000000"), "manufacturing")

        # db.add should NOT be called for estimate
        mock_db.add.assert_not_called()


# ─── Test: TaxEngineService.calculate (legacy) ───────────

class TestLegacyCalculate:
    """Test the legacy calculate() method for backward compat."""

    @pytest.mark.asyncio
    async def test_calculate_produces_calculation(self, mock_db, sample_tax_rule_food):
        """Should create a TaxCalculation object."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = sample_tax_rule_food
        mock_db.execute = AsyncMock(return_value=mock_result)

        engine = TaxEngineService(mock_db)
        calc = await engine.calculate(
            user_id="user-001",
            revenue=Decimal("1000000000"),
            industry_code="manufacturing",
        )

        assert isinstance(calc, TaxCalculation)
        assert calc.user_id == "user-001"
        assert calc.revenue == Decimal("1000000000")
        assert calc.status == CalculationStatus.DRAFT
        assert calc.is_finalized is False

    @pytest.mark.asyncio
    async def test_calculate_creates_audit_log(self, mock_db, sample_tax_rule_food):
        """Should create audit log entry (db.add called for calc + audit)."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = sample_tax_rule_food
        mock_db.execute = AsyncMock(return_value=mock_result)

        engine = TaxEngineService(mock_db)
        await engine.calculate(
            user_id="user-001",
            revenue=Decimal("500000000"),
            industry_code="manufacturing",
        )

        # db.add should be called twice: TaxCalculation + AuditLog
        assert mock_db.add.call_count == 2

    @pytest.mark.asyncio
    async def test_calculate_with_period(self, mock_db, sample_tax_rule_food):
        """Should record period info (year, quarter, month)."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = sample_tax_rule_food
        mock_db.execute = AsyncMock(return_value=mock_result)

        engine = TaxEngineService(mock_db)
        calc = await engine.calculate(
            user_id="user-001",
            revenue=Decimal("1250000000"),
            industry_code="manufacturing",
            period_year=2025,
            period_quarter=4,
            period_month=12,
        )

        assert calc.period_year == 2025
        assert calc.period_quarter == 4
        assert calc.period_month == 12

    @pytest.mark.asyncio
    async def test_calculate_links_transaction(self, mock_db, sample_tax_rule_food):
        """Should link calculation to a specific transaction."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = sample_tax_rule_food
        mock_db.execute = AsyncMock(return_value=mock_result)

        engine = TaxEngineService(mock_db)
        calc = await engine.calculate(
            user_id="user-001",
            revenue=Decimal("25000000"),
            industry_code="manufacturing",
            transaction_id="tx-001",
        )

        assert calc.transaction_id == "tx-001"


# ─── Test: Decimal Precision ─────────────────────────────

class TestDecimalPrecision:
    """Verify all calculations use Decimal, not float."""

    @pytest.mark.asyncio
    async def test_amounts_are_decimal(self, mock_db, sample_tax_rule_food):
        """All monetary amounts should be Decimal type."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = sample_tax_rule_food
        mock_db.execute = AsyncMock(return_value=mock_result)

        engine = TaxEngineService(mock_db)
        calc = await engine.calculate(
            user_id="user-001",
            revenue=Decimal("850000000"),
            industry_code="manufacturing",
        )

        assert isinstance(calc.revenue, Decimal)
        assert isinstance(calc.vat_amount, Decimal)
        assert isinstance(calc.pit_amount, Decimal)
        assert isinstance(calc.total_tax, Decimal)

    def test_level_thresholds_are_decimal(self):
        """Threshold constants should be Decimal."""
        assert isinstance(THRESHOLD_EXEMPT, Decimal)


# ─── Test: Classification Service ─────────────────────────

class TestClassificationService:
    """Test the rule-based classification engine."""

    def test_income_keywords(self):
        from app.services.classification_service import ClassificationService
        from app.models.transaction import TransactionCategory

        svc = ClassificationService()

        cat, label = svc.classify("Chuyen khoan tu NGUYEN VAN A", is_income=True)
        assert cat == TransactionCategory.REVENUE

        cat, label = svc.classify("GRAB FOOD thanh toan", is_income=True)
        assert cat == TransactionCategory.REVENUE

    def test_expense_keywords(self):
        from app.services.classification_service import ClassificationService
        from app.models.transaction import TransactionCategory

        svc = ClassificationService()

        cat, label = svc.classify("Mua nguyen lieu tra sua", is_income=False)
        assert cat == TransactionCategory.EXPENSE

        cat, label = svc.classify("Tien dien thang 10", is_income=False)
        assert cat == TransactionCategory.EXPENSE

    def test_unknown_classification(self):
        from app.services.classification_service import ClassificationService
        from app.models.transaction import TransactionCategory

        svc = ClassificationService()
        cat, label = svc.classify("Giao dich khong ro", is_income=False)
        assert cat == TransactionCategory.UNKNOWN
        assert label == "Chưa phân loại"
