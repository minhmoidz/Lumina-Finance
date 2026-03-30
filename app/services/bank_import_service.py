"""
╔══════════════════════════════════════════════════════════════╗
║  BANK IMPORT SERVICE — CSV parsing & normalization          ║
║  ─────────────────────────────────────────────               ║
║  Parses CSV bank statements into raw transactions           ║
║  Normalizes descriptions, amounts, dates                    ║
║  Applies basic rule-based classification                    ║
╚══════════════════════════════════════════════════════════════╝
"""
import io
import csv
import re
from datetime import datetime
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger

from app.models.transaction import (
    Transaction, TransactionType, TransactionStatus,
    TransactionCategory, TransactionSource, PaymentMethod,
)
from app.services.classification_service import ClassificationService


class BankImportService:
    """
    Import bank CSV statements and create raw transactions.

    Supported formats:
    - Vietcombank (VCB)
    - Techcombank (TCB)
    - MB Bank (MB)
    - Generic CSV (date, description, amount, balance)
    """

    # Column mapping presets per bank
    BANK_FORMATS = {
        "VCB": {
            "date_col": "Ngày GD",
            "description_col": "Diễn giải",
            "debit_col": "Ghi nợ",
            "credit_col": "Ghi có",
            "balance_col": "Số dư",
            "date_format": "%d/%m/%Y",
        },
        "TCB": {
            "date_col": "Ngày",
            "description_col": "Nội dung",
            "debit_col": "Số tiền ghi nợ",
            "credit_col": "Số tiền ghi có",
            "balance_col": "Số dư",
            "date_format": "%d/%m/%Y",
        },
        "GENERIC": {
            "date_col": "date",
            "description_col": "description",
            "debit_col": "debit",
            "credit_col": "credit",
            "balance_col": "balance",
            "date_format": "%d/%m/%Y",
        },
    }

    def __init__(self, db: AsyncSession):
        self.db = db
        self.classifier = ClassificationService()

    async def import_csv(
        self,
        user_id: str,
        file_content: bytes,
        bank_code: str = "GENERIC",
        bank_account_id: Optional[str] = None,
    ) -> dict:
        """
        Parse CSV file and create raw → normalized → classified transactions.

        Returns: {total_rows, imported_count, skipped_count, errors, transactions}
        """
        fmt = self.BANK_FORMATS.get(bank_code.upper(), self.BANK_FORMATS["GENERIC"])
        transactions = []
        errors = []
        skipped = 0

        try:
            # Detect encoding and parse CSV
            text = file_content.decode("utf-8-sig")  # Handle BOM
            reader = csv.DictReader(io.StringIO(text))
            rows = list(reader)
        except Exception as e:
            logger.error(f"CSV parse error: {e}")
            return {
                "total_rows": 0, "imported_count": 0,
                "skipped_count": 0, "errors": [f"CSV parse error: {str(e)}"],
                "transactions": [],
            }

        total_rows = len(rows)
        logger.info(f"Parsing {total_rows} rows from {bank_code} CSV")

        for i, row in enumerate(rows):
            try:
                # 1. Extract raw fields
                raw_date = row.get(fmt["date_col"], "").strip()
                raw_desc = row.get(fmt["description_col"], "").strip()
                raw_debit = self._parse_amount(row.get(fmt["debit_col"], ""))
                raw_credit = self._parse_amount(row.get(fmt["credit_col"], ""))
                raw_balance = self._parse_amount(row.get(fmt["balance_col"], ""))

                if not raw_desc or (raw_debit == 0 and raw_credit == 0):
                    skipped += 1
                    continue

                # 2. Normalize
                tx_date = self._parse_date(raw_date, fmt["date_format"])
                if tx_date is None:
                    errors.append(f"Row {i+1}: Invalid date '{raw_date}'")
                    skipped += 1
                    continue

                is_income = raw_credit > 0
                amount = raw_credit if is_income else raw_debit
                normalized_desc = self._normalize_description(raw_desc)

                # 3. Classify
                category, category_label = self.classifier.classify(
                    normalized_desc, is_income
                )

                # 4. Create transaction
                tx = Transaction(
                    user_id=user_id,
                    description=normalized_desc,
                    amount=amount,
                    type=TransactionType.INCOME if is_income else TransactionType.EXPENSE,
                    status=TransactionStatus.CLASSIFIED,
                    category=category,
                    category_label=category_label,
                    source=TransactionSource.BANK_IMPORT,
                    payment_method=PaymentMethod.BANK,
                    transaction_date=tx_date,
                    bank_account_id=bank_account_id,
                    bank_balance=raw_balance if raw_balance > 0 else None,
                    raw_description=raw_desc,
                    raw_data=str(row),
                )
                self.db.add(tx)
                transactions.append(tx)

            except Exception as e:
                errors.append(f"Row {i+1}: {str(e)}")
                skipped += 1

        await self.db.flush()
        logger.info(
            f"Import complete: {len(transactions)} imported, {skipped} skipped, {len(errors)} errors"
        )

        return {
            "total_rows": total_rows,
            "imported_count": len(transactions),
            "skipped_count": skipped,
            "errors": errors[:10],  # Limit error messages
            "transactions": transactions,
        }

    # ─── Helpers ─────────────────────────────────────────────

    def _parse_amount(self, raw: str) -> float:
        """Parse Vietnamese-formatted amounts: '1.500.000' or '1,500,000'."""
        if not raw or not raw.strip():
            return 0
        cleaned = raw.strip().replace(".", "").replace(",", "").replace(" ", "")
        cleaned = re.sub(r"[^\d.-]", "", cleaned)
        try:
            return abs(float(cleaned))
        except ValueError:
            return 0

    def _parse_date(self, raw: str, fmt: str) -> Optional[datetime]:
        """Parse date with multiple format fallbacks."""
        formats = [fmt, "%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y"]
        for f in formats:
            try:
                return datetime.strptime(raw.strip(), f)
            except (ValueError, AttributeError):
                continue
        return None

    def _normalize_description(self, raw: str) -> str:
        """Clean up bank transaction descriptions."""
        # Remove reference numbers
        desc = re.sub(r"(FT\d+|REF[:\s]*\S+|MA GD[:\s]*\S+)", "", raw)
        # Remove excessive whitespace
        desc = re.sub(r"\s+", " ", desc).strip()
        # Capitalize first letter
        if desc:
            desc = desc[0].upper() + desc[1:]
        return desc or raw
