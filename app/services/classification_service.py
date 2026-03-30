"""
Classification Service — Rule-based transaction categorization
"""
from app.models.transaction import TransactionCategory


class ClassificationService:
    """
    Rule-based classifier for bank transactions.
    Maps description keywords → TransactionCategory.

    In Phase 2, this will be replaced/augmented with ML-based classification.
    """

    # Keyword → (category, label) mapping
    INCOME_RULES = [
        (["chuyen khoan", "ck tu", "nhan tien", "thanh toan"], TransactionCategory.REVENUE, "Chuyển khoản nhận"),
        (["grab", "shopee", "gojek", "baemin", "food"], TransactionCategory.REVENUE, "Bán online"),
        (["tien mat", "ban hang", "doanh thu"], TransactionCategory.REVENUE, "Bán hàng"),
        (["hoan tien", "refund", "tra lai"], TransactionCategory.REFUND, "Hoàn tiền"),
        (["vay", "cho vay", "loan"], TransactionCategory.LOAN, "Cho vay"),
    ]

    EXPENSE_RULES = [
        (["nguyen lieu", "nguyên liệu", "nhap hang", "ncc"], TransactionCategory.EXPENSE, "Nguyên liệu"),
        (["tien dien", "tien nuoc", "internet", "dien luc"], TransactionCategory.EXPENSE, "Chi phí cố định"),
        (["luong", "lương", "nhan su", "bhxh"], TransactionCategory.EXPENSE, "Nhân sự"),
        (["sua chua", "bao tri", "bảo trì"], TransactionCategory.EXPENSE, "Sửa chữa"),
        (["thue", "thuế", "nop thue"], TransactionCategory.EXPENSE, "Thuế & phí"),
        (["chuyen noi bo", "chuyen tk"], TransactionCategory.INTERNAL_TRANSFER, "Chuyển nội bộ"),
        (["vay", "tra no", "trả nợ"], TransactionCategory.BORROW, "Trả nợ vay"),
    ]

    def classify(self, description: str, is_income: bool) -> tuple[TransactionCategory, str]:
        """
        Classify a transaction based on description keywords.
        Returns (category, category_label).
        """
        desc_lower = self._normalize(description)
        rules = self.INCOME_RULES if is_income else self.EXPENSE_RULES

        for keywords, category, label in rules:
            if any(kw in desc_lower for kw in keywords):
                return category, label

        # Default
        if is_income:
            return TransactionCategory.REVENUE, "Thu khác"
        return TransactionCategory.UNKNOWN, "Chưa phân loại"

    def _normalize(self, text: str) -> str:
        """Normalize Vietnamese text for keyword matching."""
        return (
            text.lower()
            .replace("ă", "a").replace("â", "a").replace("đ", "d")
            .replace("ê", "e").replace("ô", "o").replace("ơ", "o")
            .replace("ư", "u").replace("ạ", "a").replace("ả", "a")
            .replace("ã", "a").replace("ấ", "a").replace("ầ", "a")
        )
