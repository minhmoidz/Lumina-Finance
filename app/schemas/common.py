"""
Common Schemas — Shared response models for API consistency.
"""
from typing import Optional, Generic, TypeVar
from pydantic import BaseModel

T = TypeVar("T")


class APIResponse(BaseModel, Generic[T]):
    """Standard API response wrapper for ALL endpoints."""
    success: bool = True
    message: str = "OK"
    data: Optional[T] = None
    error_code: Optional[str] = None


class PaginatedResponse(BaseModel, Generic[T]):
    """Paginated response for list endpoints."""
    items: list[T]
    total: int
    page: int
    page_size: int
    total_pages: int
