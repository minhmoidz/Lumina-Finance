"""
Pytest configuration — shared fixtures for all tests.
Updated for TT 152/2025/TT-BTC TaxRule model.
"""
import asyncio
import pytest
import pytest_asyncio
from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.tax_rule import TaxRule, IndustryGroup, PITMethod, RevenueLevel
from app.models.transaction import (
    Transaction, TransactionType, TransactionStatus,
    TransactionCategory, TransactionSource, PaymentMethod,
)
from app.models.user import User
from app.models.business_profile import BusinessProfile


@pytest.fixture(scope="session")
def event_loop():
    """Create an event loop for the entire test session."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def mock_db():
    """Mock async database session."""
    db = AsyncMock(spec=AsyncSession)
    db.add = MagicMock()
    db.flush = AsyncMock()
    db.commit = AsyncMock()
    db.rollback = AsyncMock()
    return db


@pytest.fixture
def sample_tax_rule_food():
    """Tax rule for food service — Level 1 PP A (TT 152/2025)."""
    return TaxRule(
        id="rule-food-001",
        rule_name="Dịch vụ ăn uống — Bậc 1 PP A",
        rule_code="TT152_MANUFACTURING_L1_A",
        industry_code="manufacturing",
        industry_group=IndustryGroup.MANUFACTURING,
        industry_name="SX, vận tải, XD có NVL (bao gồm ăn uống)",
        revenue_level=RevenueLevel.LEVEL_1,
        revenue_threshold_min=Decimal("500000000"),
        revenue_threshold_max=Decimal("3000000000"),
        vat_rate=Decimal("0.03"),
        pit_rate=Decimal("0.015"),
        pit_profit_rate=Decimal("0.15"),
        pit_method=PITMethod.RATE_ON_REVENUE,
        exempt_threshold=Decimal("500000000"),
        ledger_template="S2a-HKD",
        effective_date=date(2025, 7, 1),
        expiry_date=None,
        is_active=True,
        legal_reference="TT 152/2025/TT-BTC, Đ10 K2",
        version=1,
    )


@pytest.fixture
def sample_tax_rule_service():
    """Tax rule for IT service industry — Level 1 PP A (TT 152/2025)."""
    return TaxRule(
        id="rule-service-001",
        rule_name="Dịch vụ CNTT — Bậc 1 PP A",
        rule_code="TT152_SERVICES_L1_A",
        industry_code="services",
        industry_group=IndustryGroup.SERVICES,
        industry_name="Dịch vụ, XD không bao thầu NVL",
        revenue_level=RevenueLevel.LEVEL_1,
        revenue_threshold_min=Decimal("500000000"),
        revenue_threshold_max=Decimal("3000000000"),
        vat_rate=Decimal("0.05"),
        pit_rate=Decimal("0.02"),
        pit_profit_rate=Decimal("0.15"),
        pit_method=PITMethod.RATE_ON_REVENUE,
        exempt_threshold=Decimal("500000000"),
        ledger_template="S2a-HKD",
        effective_date=date(2025, 7, 1),
        expiry_date=None,
        is_active=True,
        legal_reference="TT 152/2025/TT-BTC, Đ10 K2",
        version=1,
    )


@pytest.fixture
def sample_tax_rule_expired():
    """Expired tax rule for testing date validation."""
    return TaxRule(
        id="rule-expired-001",
        rule_name="Dịch vụ ăn uống (cũ — TT40/2021)",
        rule_code="TT40_FOOD_56_OLD",
        industry_code="56",
        industry_group=IndustryGroup.MANUFACTURING,
        industry_name="Dịch vụ ăn uống (cũ)",
        revenue_level=RevenueLevel.LEVEL_1,
        revenue_threshold_min=Decimal("100000000"),
        revenue_threshold_max=Decimal("3000000000"),
        vat_rate=Decimal("0.02"),
        pit_rate=Decimal("0.01"),
        pit_profit_rate=Decimal("0.15"),
        pit_method=PITMethod.RATE_ON_REVENUE,
        exempt_threshold=Decimal("100000000"),
        ledger_template="S2a-HKD",
        effective_date=date(2019, 1, 1),
        expiry_date=date(2021, 7, 31),
        is_active=True,
        legal_reference="Thông tư 40/2021/TT-BTC (hết hiệu lực)",
        version=1,
    )


@pytest.fixture
def sample_user():
    return User(
        id="user-001",
        phone="0912345678",
        full_name="Nguyễn Văn Test",
        hashed_password="hashed",
        is_active=True,
    )


@pytest.fixture
def sample_transaction():
    return Transaction(
        id="tx-001",
        user_id="user-001",
        description="Bán 50 ly cà phê",
        amount=2_500_000,
        type=TransactionType.INCOME,
        status=TransactionStatus.CLASSIFIED,
        category=TransactionCategory.REVENUE,
        category_label="Bán hàng",
        source=TransactionSource.MANUAL,
        payment_method=PaymentMethod.CASH,
        transaction_date=datetime(2024, 10, 24, 14, 30, tzinfo=timezone.utc),
    )
