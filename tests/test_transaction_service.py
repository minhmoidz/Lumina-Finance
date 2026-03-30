"""
Transaction State Machine Tests
"""
import pytest
from app.models.transaction import Transaction, TransactionStatus, TransactionType, VALID_TRANSITIONS


class TestTransactionStateMachine:
    """Test valid state transitions."""

    def test_raw_to_normalized(self, sample_transaction):
        sample_transaction.status = TransactionStatus.RAW
        assert sample_transaction.can_transition_to(TransactionStatus.NORMALIZED)

    def test_raw_to_rejected(self, sample_transaction):
        sample_transaction.status = TransactionStatus.RAW
        assert sample_transaction.can_transition_to(TransactionStatus.REJECTED)

    def test_raw_cannot_skip_to_confirmed(self, sample_transaction):
        sample_transaction.status = TransactionStatus.RAW
        assert not sample_transaction.can_transition_to(TransactionStatus.CONFIRMED)

    def test_classified_to_confirmed(self, sample_transaction):
        sample_transaction.status = TransactionStatus.CLASSIFIED
        assert sample_transaction.can_transition_to(TransactionStatus.CONFIRMED)

    def test_confirmed_to_booked(self, sample_transaction):
        sample_transaction.status = TransactionStatus.CONFIRMED
        assert sample_transaction.can_transition_to(TransactionStatus.BOOKED)

    def test_booked_is_terminal(self, sample_transaction):
        sample_transaction.status = TransactionStatus.BOOKED
        assert not sample_transaction.can_transition_to(TransactionStatus.CONFIRMED)
        assert not sample_transaction.can_transition_to(TransactionStatus.RAW)

    def test_rejected_is_terminal(self, sample_transaction):
        sample_transaction.status = TransactionStatus.REJECTED
        assert not sample_transaction.can_transition_to(TransactionStatus.CLASSIFIED)

    def test_all_transitions_covered(self):
        """Every status should have an entry in VALID_TRANSITIONS."""
        for status in TransactionStatus:
            assert status in VALID_TRANSITIONS


class TestBankImportParsing:
    """Test CSV parsing utilities."""

    def test_parse_amount_vn_format(self):
        from app.services.bank_import_service import BankImportService
        service = BankImportService.__new__(BankImportService)

        assert service._parse_amount("1.500.000") == 1_500_000
        assert service._parse_amount("850.000") == 850_000
        assert service._parse_amount("2.500.000") == 2_500_000
        assert service._parse_amount("") == 0
        assert service._parse_amount("  ") == 0

    def test_parse_date_formats(self):
        from app.services.bank_import_service import BankImportService
        service = BankImportService.__new__(BankImportService)

        result = service._parse_date("24/10/2024", "%d/%m/%Y")
        assert result is not None
        assert result.day == 24
        assert result.month == 10

        result = service._parse_date("2024-10-24", "%d/%m/%Y")  # Should fall back
        assert result is not None

        result = service._parse_date("invalid", "%d/%m/%Y")
        assert result is None

    def test_normalize_description(self):
        from app.services.bank_import_service import BankImportService
        service = BankImportService.__new__(BankImportService)

        result = service._normalize_description("FT12345 CHUYEN KHOAN TU NGUYEN VAN A")
        assert "FT12345" not in result
        assert "CHUYEN" in result.upper()
