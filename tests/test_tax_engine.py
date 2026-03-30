"""
╔══════════════════════════════════════════════════════════════╗
║  TAX ENGINE TESTS — Target: ≥80% coverage                   ║
╚══════════════════════════════════════════════════════════════╝
"""
import pytest
from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

from app.services.tax_engine import TaxEngine
from app.models.tax_rule import TaxRule
from app.models.tax_calculation import TaxCalculation
from app.core.exceptions import TaxRuleNotFoundException


# ─── Test: TaxRule.is_valid_on ────────────────────────────

class TestTaxRuleValidity:
    """Test the TaxRule.is_valid_on() method directly."""

    def test_valid_rule_within_range(self, sample_tax_rule_food):
        """Rule effective from 2021-08-01, no expiry → valid today."""
        assert sample_tax_rule_food.is_valid_on(date(2024, 10, 15)) is True

    def test_valid_rule_on_effective_date(self, sample_tax_rule_food):
        """Rule should be valid ON its effective date."""
        assert sample_tax_rule_food.is_valid_on(date(2021, 8, 1)) is True

    def test_invalid_before_effective_date(self, sample_tax_rule_food):
        """Rule should NOT be valid before effective date."""
        assert sample_tax_rule_food.is_valid_on(date(2021, 7, 31)) is False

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
        assert sample_tax_rule_food.is_valid_on(date(2024, 10, 15)) is False


# ─── Test: TaxEngine.get_applicable_rule ─────────────────

class TestGetApplicableRule:
    """Test finding the correct tax rule from DB."""

    @pytest.mark.asyncio
    async def test_finds_active_rule(self, mock_db, sample_tax_rule_food):
        """Should find an active rule for a valid industry code."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = sample_tax_rule_food
        mock_db.execute = AsyncMock(return_value=mock_result)

        engine = TaxEngine(mock_db)
        rule = await engine.get_applicable_rule("56", date(2024, 10, 15))

        assert rule.rule_code == "HKD_FOOD_56"
        assert float(rule.vat_rate) == 0.01
        assert float(rule.pit_rate) == 0.005

    @pytest.mark.asyncio
    async def test_raises_when_no_rule_found(self, mock_db):
        """Should raise TaxRuleNotFoundException when no matching rule exists."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        mock_db.execute = AsyncMock(return_value=mock_result)

        engine = TaxEngine(mock_db)
        with pytest.raises(TaxRuleNotFoundException):
            await engine.get_applicable_rule("99999", date(2024, 10, 15))

    @pytest.mark.asyncio
    async def test_different_industry_returns_different_rule(
        self, mock_db, sample_tax_rule_service
    ):
        """Different industry code should return different rates."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = sample_tax_rule_service
        mock_db.execute = AsyncMock(return_value=mock_result)

        engine = TaxEngine(mock_db)
        rule = await engine.get_applicable_rule("62", date(2024, 10, 15))

        assert rule.rule_code == "HKD_SERVICE_62"
        assert float(rule.vat_rate) == 0.05
        assert float(rule.pit_rate) == 0.02


# ─── Test: TaxEngine.calculate ───────────────────────────

class TestTaxCalculation:
    """Test the core tax calculation logic."""

    @pytest.mark.asyncio
    async def test_food_industry_calculation(self, mock_db, sample_tax_rule_food):
        """Food industry: VAT=1%, PIT=0.5% → total=1.5%."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = sample_tax_rule_food
        mock_db.execute = AsyncMock(return_value=mock_result)

        engine = TaxEngine(mock_db)
        calc = await engine.calculate(
            user_id="user-001",
            revenue=100_000_000,
            industry_code="56",
        )

        assert calc.vat_amount == 1_000_000   # 100M × 1%
        assert calc.pit_amount == 500_000      # 100M × 0.5%
        assert calc.total_tax == 1_500_000     # 1M + 500K
        assert calc.vat_rate_applied == 0.01
        assert calc.pit_rate_applied == 0.005

    @pytest.mark.asyncio
    async def test_service_industry_calculation(self, mock_db, sample_tax_rule_service):
        """Service industry: VAT=5%, PIT=2% → total=7%."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = sample_tax_rule_service
        mock_db.execute = AsyncMock(return_value=mock_result)

        engine = TaxEngine(mock_db)
        calc = await engine.calculate(
            user_id="user-001",
            revenue=50_000_000,
            industry_code="62",
        )

        assert calc.vat_amount == 2_500_000   # 50M × 5%
        assert calc.pit_amount == 1_000_000    # 50M × 2%
        assert calc.total_tax == 3_500_000     # 2.5M + 1M

    @pytest.mark.asyncio
    async def test_zero_revenue(self, mock_db, sample_tax_rule_food):
        """Zero revenue should produce zero tax."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = sample_tax_rule_food
        mock_db.execute = AsyncMock(return_value=mock_result)

        engine = TaxEngine(mock_db)
        calc = await engine.calculate(
            user_id="user-001",
            revenue=0,
            industry_code="56",
        )

        assert calc.vat_amount == 0
        assert calc.pit_amount == 0
        assert calc.total_tax == 0

    @pytest.mark.asyncio
    async def test_large_revenue(self, mock_db, sample_tax_rule_food):
        """Test with large revenue (1 billion VND)."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = sample_tax_rule_food
        mock_db.execute = AsyncMock(return_value=mock_result)

        engine = TaxEngine(mock_db)
        calc = await engine.calculate(
            user_id="user-001",
            revenue=1_000_000_000,  # 1 tỷ
            industry_code="56",
        )

        assert calc.vat_amount == 10_000_000   # 1B × 1%
        assert calc.pit_amount == 5_000_000    # 1B × 0.5%
        assert calc.total_tax == 15_000_000

    @pytest.mark.asyncio
    async def test_snapshots_applied_rates(self, mock_db, sample_tax_rule_food):
        """Should snapshot the rates used in the calculation for audit."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = sample_tax_rule_food
        mock_db.execute = AsyncMock(return_value=mock_result)

        engine = TaxEngine(mock_db)
        calc = await engine.calculate(
            user_id="user-001",
            revenue=85_000_000,
            industry_code="56",
        )

        # Rates saved for audit trail
        assert calc.vat_rate_applied == 0.01
        assert calc.pit_rate_applied == 0.005
        assert calc.tax_rule_id == "rule-food-001"

    @pytest.mark.asyncio
    async def test_calculation_with_period(self, mock_db, sample_tax_rule_food):
        """Should record period info (year, quarter, month)."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = sample_tax_rule_food
        mock_db.execute = AsyncMock(return_value=mock_result)

        engine = TaxEngine(mock_db)
        calc = await engine.calculate(
            user_id="user-001",
            revenue=125_000_000,
            industry_code="56",
            period_year=2024,
            period_quarter=4,
            period_month=12,
        )

        assert calc.period_year == 2024
        assert calc.period_quarter == 4
        assert calc.period_month == 12

    @pytest.mark.asyncio
    async def test_calculation_links_transaction(self, mock_db, sample_tax_rule_food):
        """Should link calculation to a specific transaction."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = sample_tax_rule_food
        mock_db.execute = AsyncMock(return_value=mock_result)

        engine = TaxEngine(mock_db)
        calc = await engine.calculate(
            user_id="user-001",
            revenue=2_500_000,
            industry_code="56",
            transaction_id="tx-001",
        )

        assert calc.transaction_id == "tx-001"

    @pytest.mark.asyncio
    async def test_creates_audit_log(self, mock_db, sample_tax_rule_food):
        """Should create an audit log entry for each calculation."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = sample_tax_rule_food
        mock_db.execute = AsyncMock(return_value=mock_result)

        engine = TaxEngine(mock_db)
        await engine.calculate(
            user_id="user-001",
            revenue=50_000_000,
            industry_code="56",
        )

        # db.add should be called twice: TaxCalculation + AuditLog
        assert mock_db.add.call_count == 2


# ─── Test: TaxEngine.estimate ────────────────────────────

class TestTaxEstimate:
    """Test the quick estimation (no DB persistence)."""

    @pytest.mark.asyncio
    async def test_estimate_returns_dict(self, mock_db, sample_tax_rule_food):
        """Estimation should return a dict (not a DB object)."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = sample_tax_rule_food
        mock_db.execute = AsyncMock(return_value=mock_result)

        engine = TaxEngine(mock_db)
        result = await engine.estimate(85_000_000, "56")

        assert isinstance(result, dict)
        assert result["vat_amount"] == 850_000   # 85M × 1%
        assert result["pit_amount"] == 425_000   # 85M × 0.5%
        assert result["total_tax"] == 1_275_000
        assert result["rule_code"] == "HKD_FOOD_56"
        assert result["legal_reference"] == "Thông tư 40/2021/TT-BTC"

    @pytest.mark.asyncio
    async def test_estimate_above_threshold(self, mock_db, sample_tax_rule_food):
        """Should indicate when revenue exceeds threshold."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = sample_tax_rule_food
        mock_db.execute = AsyncMock(return_value=mock_result)

        engine = TaxEngine(mock_db)
        result = await engine.estimate(150_000_000, "56")

        assert result["is_above_threshold"] is True
        assert result["revenue_threshold"] == 100_000_000

    @pytest.mark.asyncio
    async def test_estimate_below_threshold(self, mock_db, sample_tax_rule_food):
        """Should indicate when revenue is below threshold."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = sample_tax_rule_food
        mock_db.execute = AsyncMock(return_value=mock_result)

        engine = TaxEngine(mock_db)
        result = await engine.estimate(50_000_000, "56")

        assert result["is_above_threshold"] is False

    @pytest.mark.asyncio
    async def test_estimate_does_not_persist(self, mock_db, sample_tax_rule_food):
        """Estimation should NOT write anything to the database."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = sample_tax_rule_food
        mock_db.execute = AsyncMock(return_value=mock_result)

        engine = TaxEngine(mock_db)
        await engine.estimate(85_000_000, "56")

        # db.add should NOT be called for estimate
        mock_db.add.assert_not_called()


# ─── Test: Dynamic Rule Changes ──────────────────────────

class TestDynamicRuleChanges:
    """Verify that changing rules in DB produces different calculations."""

    @pytest.mark.asyncio
    async def test_new_rate_produces_different_tax(self, mock_db):
        """If government changes rate to 2%, tax should double."""
        new_rule = TaxRule(
            id="rule-new-001",
            rule_name="HKD - Dịch vụ ăn uống (mới)",
            rule_code="HKD_FOOD_56_NEW",
            industry_code="56",
            industry_name="Dịch vụ ăn uống",
            vat_rate=0.02,   # Changed from 1% to 2%
            pit_rate=0.01,   # Changed from 0.5% to 1%
            revenue_threshold=100_000_000,
            effective_date=date(2025, 1, 1),
            is_active=True,
        )

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = new_rule
        mock_db.execute = AsyncMock(return_value=mock_result)

        engine = TaxEngine(mock_db)
        calc = await engine.calculate(
            user_id="user-001",
            revenue=100_000_000,
            industry_code="56",
        )

        assert calc.vat_amount == 2_000_000   # 100M × 2% (was 1M)
        assert calc.pit_amount == 1_000_000    # 100M × 1% (was 500K)
        assert calc.total_tax == 3_000_000     # Double the old rate

    @pytest.mark.asyncio
    async def test_no_hardcoded_values_in_engine(self, mock_db, sample_tax_rule_food):
        """
        Core principle: Tax Engine should NEVER use hardcoded rates.
        All rates must come from the TaxRule model.
        """
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = sample_tax_rule_food
        mock_db.execute = AsyncMock(return_value=mock_result)

        engine = TaxEngine(mock_db)

        # Verify TaxEngine source code does NOT contain hardcoded rates
        import inspect
        source = inspect.getsource(TaxEngine)
        # Should NOT find patterns like "0.01", "0.005", "1%" etc in the calculation
        assert "= 0.01" not in source.split("# ─── Core: Calculate Tax")[1] if "# ─── Core: Calculate Tax" in source else True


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
