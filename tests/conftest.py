"""
Pytest configuration — shared fixtures for all tests
"""
import asyncio
import pytest
import pytest_asyncio
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock, MagicMock
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.tax_rule import TaxRule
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
    """Tax rule for food service industry (56)."""
    return TaxRule(
        id="rule-food-001",
        rule_name="HKD - Dịch vụ ăn uống",
        rule_code="HKD_FOOD_56",
        industry_code="56",
        industry_name="Dịch vụ ăn uống",
        vat_rate=0.01,
        pit_rate=0.005,
        revenue_threshold=100_000_000,
        effective_date=date(2021, 8, 1),
        expiry_date=None,
        is_active=True,
        legal_reference="Thông tư 40/2021/TT-BTC",
    )


@pytest.fixture
def sample_tax_rule_service():
    """Tax rule for service industry (62)."""
    return TaxRule(
        id="rule-service-001",
        rule_name="HKD - Dịch vụ",
        rule_code="HKD_SERVICE_62",
        industry_code="62",
        industry_name="Dịch vụ công nghệ",
        vat_rate=0.05,
        pit_rate=0.02,
        revenue_threshold=100_000_000,
        effective_date=date(2021, 8, 1),
        expiry_date=None,
        is_active=True,
        legal_reference="Thông tư 40/2021/TT-BTC",
    )


@pytest.fixture
def sample_tax_rule_expired():
    """Expired tax rule for testing date validation."""
    return TaxRule(
        id="rule-expired-001",
        rule_name="HKD - Dịch vụ ăn uống (cũ)",
        rule_code="HKD_FOOD_56_OLD",
        industry_code="56",
        industry_name="Dịch vụ ăn uống",
        vat_rate=0.02,
        pit_rate=0.01,
        revenue_threshold=100_000_000,
        effective_date=date(2019, 1, 1),
        expiry_date=date(2021, 7, 31),
        is_active=True,
        legal_reference="Thông tư cũ",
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
