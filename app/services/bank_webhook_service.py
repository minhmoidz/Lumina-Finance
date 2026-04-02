"""
Bank Webhook Service — Auto-process bank transactions from Casso/Sepay webhooks.

Flow: Bank → Casso/Sepay → Webhook POST → Normalize → Classify → Create Transaction
"""
import hashlib
import hmac
import json
from datetime import datetime
from typing import Optional

from loguru import logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.transaction import Transaction as TransactionModel
from app.models.bank_account import BankAccount
from app.models.audit_log import AuditLog
from app.services.classification_service import ClassificationService

settings = get_settings()
_classifier = ClassificationService()


class BankWebhookService:
    """
    Processes incoming webhook data from Casso/Sepay
    and converts them into RevTax transactions.
    """

    def __init__(self, db: AsyncSession):
        self.db = db

    # ── Casso Webhook ─────────────────────────────────────────────

    async def process_casso_webhook(self, payload: dict, user_id: str) -> list[dict]:
        """
        Process Casso webhook payload.

        Casso gửi batch (nhiều giao dịch cùng lúc), format:
        {"error": 0, "data": [{"id", "tid", "description", "amount", "when", "bank_sub_acc_id", ...}]}
        """
        results = []
        transactions = payload.get("data", [])

        if not transactions:
            logger.warning("Casso webhook: empty data")
            return results

        for tx_data in transactions:
            try:
                result = await self._create_transaction_from_bank(
                    user_id=user_id,
                    source="casso",
                    external_id=str(tx_data.get("id", "")),
                    reference=tx_data.get("tid", ""),
                    description=tx_data.get("description", ""),
                    amount=abs(tx_data.get("amount", 0)),
                    is_income=tx_data.get("amount", 0) > 0,
                    transaction_date=self._parse_datetime(tx_data.get("when")),
                    bank_account=tx_data.get("bank_sub_acc_id", ""),
                    bank_name=tx_data.get("bankName", ""),
                    bank_code=tx_data.get("bankAbbreviation", ""),
                    balance_after=tx_data.get("cusum_balance"),
                )
                results.append(result)
            except Exception as e:
                logger.error(f"Casso tx processing error: {e}")
                results.append({"error": str(e), "external_id": tx_data.get("id")})

        return results

    # ── Sepay Webhook ─────────────────────────────────────────────

    async def process_sepay_webhook(self, payload: dict, user_id: str) -> list[dict]:
        """
        Process Sepay webhook payload.

        Sepay gửi từng giao dịch riêng lẻ, format:
        {"id", "gateway", "transactionDate", "accountNumber", "transferType", "transferAmount", ...}
        """
        try:
            is_income = payload.get("transferType") == "in"
            result = await self._create_transaction_from_bank(
                user_id=user_id,
                source="sepay",
                external_id=str(payload.get("id", "")),
                reference=payload.get("referenceCode", ""),
                description=payload.get("content", "") or payload.get("description", ""),
                amount=abs(payload.get("transferAmount", 0)),
                is_income=is_income,
                transaction_date=self._parse_datetime(payload.get("transactionDate")),
                bank_account=payload.get("accountNumber", ""),
                bank_name=payload.get("gateway", ""),
                bank_code=self._extract_bank_code(payload.get("gateway", "")),
                balance_after=payload.get("accumulated"),
                payment_code=payload.get("code"),
            )
            return [result]
        except Exception as e:
            logger.error(f"Sepay tx processing error: {e}")
            return [{"error": str(e), "external_id": payload.get("id")}]

    # ── Core: Create Transaction from Bank Data ───────────────────

    async def _create_transaction_from_bank(
        self,
        user_id: str,
        source: str,
        external_id: str,
        reference: str,
        description: str,
        amount: float,
        is_income: bool,
        transaction_date: datetime,
        bank_account: str,
        bank_name: str,
        bank_code: str,
        balance_after: Optional[float] = None,
        payment_code: Optional[str] = None,
    ) -> dict:
        """Create a new transaction from bank webhook data."""

        # 1. Kiểm tra duplicate
        existing = await self.db.execute(
            select(TransactionModel).where(
                TransactionModel.user_id == user_id,
                TransactionModel.external_ref == external_id,
                TransactionModel.source == source,
            )
        )
        if existing.scalar_one_or_none():
            logger.info(f"Duplicate webhook ignored: {source}/{external_id}")
            return {"status": "duplicate", "external_id": external_id}

        # 2. Auto-classify
        category, category_label = _classifier.classify(description, is_income)

        # 3. Tạo Transaction
        acc_suffix = bank_account[-4:] if len(bank_account) > 4 else bank_account
        tx = TransactionModel(
            user_id=user_id,
            description=description,
            amount=amount,
            type="income" if is_income else "expense",
            category=category,
            category_label=category_label,
            payment_method="bank",
            transaction_date=transaction_date,
            source=source,
            external_ref=external_id,
            bank_ref=reference,
            status="classified",
            note=f"Tự động từ {source.upper()} | {bank_name} {acc_suffix}",
        )
        self.db.add(tx)

        # 4. Audit Log
        audit = AuditLog(
            user_id=user_id,
            action="bank_webhook_received",
            resource_type="transaction",
            resource_id=str(tx.id) if tx.id else None,
            description=json.dumps({
                "source": source,
                "external_id": external_id,
                "ref": reference,
                "amount": amount,
                "is_income": is_income,
                "bank": f"{bank_code} {bank_account}",
                "auto_category": category_label,
            }, ensure_ascii=False),
        )
        self.db.add(audit)

        await self.db.commit()
        await self.db.refresh(tx)

        logger.info(
            f"Bank webhook → Transaction created: "
            f"{source}/{external_id} | {'thu' if is_income else 'chi'} "
            f"{amount:,.0f} VND | {category_label}"
        )

        return {
            "status": "created",
            "transaction_id": str(tx.id),
            "external_id": external_id,
            "amount": amount,
            "type": "income" if is_income else "expense",
            "category": category_label,
            "description": description,
            "auto_classified": True,
            "needs_confirmation": True,
        }

    # ── Security: Verify Webhook Signatures ───────────────────────

    @staticmethod
    def verify_casso_webhook(payload_body: bytes, signature: str) -> bool:
        """Verify Casso HMAC-SHA256 signature (X-Casso-Signature header)."""
        if not settings.casso_webhook_secret:
            return True  # Bỏ qua nếu chưa cấu hình secret

        expected = hmac.new(
            settings.casso_webhook_secret.encode(),
            payload_body,
            hashlib.sha256,
        ).hexdigest()

        return hmac.compare_digest(expected, signature)

    @staticmethod
    def verify_sepay_webhook(api_key: str) -> bool:
        """Verify Sepay API Key (Authorization: Apikey YOUR_API_KEY)."""
        if not settings.sepay_api_key:
            return True  # Bỏ qua nếu chưa cấu hình

        return api_key == settings.sepay_api_key

    # ── Helpers ───────────────────────────────────────────────────

    @staticmethod
    def _parse_datetime(dt_str: Optional[str]) -> datetime:
        """Parse nhiều format datetime từ bank webhooks."""
        if not dt_str:
            return datetime.utcnow()

        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f", "%d/%m/%Y %H:%M:%S", "%Y-%m-%d"):
            try:
                return datetime.strptime(dt_str, fmt)
            except ValueError:
                continue

        logger.warning(f"Cannot parse datetime: {dt_str}, using now()")
        return datetime.utcnow()

    @staticmethod
    def _extract_bank_code(gateway: str) -> str:
        """Extract bank code từ Sepay gateway string như 'VCB - COMPANY'."""
        if not gateway:
            return "UNKNOWN"
        return gateway.split("-")[0].strip().upper()
