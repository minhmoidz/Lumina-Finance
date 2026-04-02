"""
Auth Schemas — Request/Response models for auth endpoints.
"""
from datetime import datetime
from pydantic import BaseModel, Field
from typing import Optional


class LoginRequest(BaseModel):
    phone: str = Field(..., min_length=9, max_length=20, examples=["0912345678"])
    password: str = Field(..., min_length=6, max_length=128)


class RegisterRequest(BaseModel):
    """
    Chỉ lấy thông tin cá nhân khi đăng ký.
    Thông tin hộ KD + ngành nghề → setup qua POST /profile/setup (onboarding flow).
    """
    phone: str = Field(..., min_length=9, max_length=20, examples=["0912345678"])
    full_name: str = Field(..., min_length=2, max_length=255, examples=["Nguyễn Văn A"])
    password: str = Field(..., min_length=6, max_length=128)
    email: Optional[str] = Field(None, examples=["user@example.com"])


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int  # seconds


class RefreshTokenRequest(BaseModel):
    refresh_token: str


class UserResponse(BaseModel):
    id: str
    phone: str
    email: Optional[str] = None
    full_name: str
    avatar_url: Optional[str] = None
    is_active: bool = True
    is_verified: bool = False
    onboarding_completed: bool = False
    onboarding_step: int = 0
    created_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class RegisterResponse(BaseModel):
    """Response sau khi đăng ký — bao gồm onboarding info để App routing đúng màn."""
    user: UserResponse
    tokens: TokenResponse
    onboarding_completed: bool = False
    onboarding_step: int = 0
    next_step: str = "setup_profile"       # App dùng để route đến màn Onboarding
    welcome_message: str                   # Hiển thị trên màn chào mừng


class LoginResponse(BaseModel):
    """Response sau khi đăng nhập — bao gồm onboarding info để routing."""
    user: UserResponse
    tokens: TokenResponse
    onboarding_completed: bool
    onboarding_step: int
    # Nếu chưa onboarding → next_step = "setup_profile"
    # Nếu đã xong → next_step = "dashboard"
    next_step: str


class ActiveTaxRuleResponse(BaseModel):
    rule_code: str
    rule_name: str
    vat_rate: float
    pit_rate: float
    vat_display: str
    pit_display: str
    tax_threshold: float
    legal_reference: Optional[str] = None

    model_config = {"from_attributes": True}


class BusinessProfileResponse(BaseModel):
    id: str
    business_name: str
    tax_id: Optional[str] = None
    id_number: Optional[str] = None
    industry_code: str
    industry_name: str
    address: Optional[str] = None
    city: Optional[str] = None
    tax_threshold: float
    tier: str
    active_tax_rule: Optional[ActiveTaxRuleResponse] = None

    model_config = {"from_attributes": True}


class UserWithProfileResponse(UserResponse):
    business_profile: Optional[BusinessProfileResponse] = None
