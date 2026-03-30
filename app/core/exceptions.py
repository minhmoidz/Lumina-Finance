"""
Lumina Finance Backend — Custom Exception Classes
"""
from fastapi import HTTPException, status


class AppException(HTTPException):
    """Base application exception with consistent JSON response."""
    def __init__(self, status_code: int, detail: str, error_code: str = "UNKNOWN"):
        super().__init__(status_code=status_code, detail={"message": detail, "error_code": error_code})


class NotFoundException(AppException):
    def __init__(self, resource: str = "Resource", resource_id: str = ""):
        detail = f"{resource} not found" + (f": {resource_id}" if resource_id else "")
        super().__init__(status_code=status.HTTP_404_NOT_FOUND, detail=detail, error_code="NOT_FOUND")


class UnauthorizedException(AppException):
    def __init__(self, detail: str = "Authentication required"):
        super().__init__(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail, error_code="UNAUTHORIZED")


class ForbiddenException(AppException):
    def __init__(self, detail: str = "Permission denied"):
        super().__init__(status_code=status.HTTP_403_FORBIDDEN, detail=detail, error_code="FORBIDDEN")


class BadRequestException(AppException):
    def __init__(self, detail: str = "Bad request"):
        super().__init__(status_code=status.HTTP_400_BAD_REQUEST, detail=detail, error_code="BAD_REQUEST")


class ConflictException(AppException):
    def __init__(self, detail: str = "Resource already exists"):
        super().__init__(status_code=status.HTTP_409_CONFLICT, detail=detail, error_code="CONFLICT")


class ValidationException(AppException):
    def __init__(self, detail: str = "Validation error"):
        super().__init__(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=detail, error_code="VALIDATION_ERROR")


class TaxRuleNotFoundException(AppException):
    def __init__(self, industry_code: str):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No active tax rule found for industry code: {industry_code}",
            error_code="TAX_RULE_NOT_FOUND",
        )


class InvalidTransactionStateException(AppException):
    def __init__(self, current_state: str, target_state: str):
        super().__init__(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot transition from '{current_state}' to '{target_state}'",
            error_code="INVALID_STATE_TRANSITION",
        )
