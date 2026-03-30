"""
Auth Schemas — Login, Register, Token responses
"""
from pydantic import BaseModel, Field
from typing import Optional


class LoginRequest(BaseModel):
    phone: str = Field(..., min_length=9, max_length=20, examples=["0912345678"])
    password: str = Field(..., min_length=6, max_length=128)


class RegisterRequest(BaseModel):
    phone: str = Field(..., min_length=9, max_length=20, examples=["0912345678"])
    full_name: str = Field(..., min_length=2, max_length=255, examples=["Nguyễn Văn A"])
    password: str = Field(..., min_length=6, max_length=128)
    email: Optional[str] = Field(None, examples=["user@example.com"])

    # Business profile (optional at registration)
    business_name: Optional[str] = Field(None, examples=["Quán Cà Phê Lumina"])
    industry_code: Optional[str] = Field("56", examples=["56"])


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
    email: Optional[str]
    full_name: str
    avatar_url: Optional[str]
    is_active: bool
    is_verified: bool
    created_at: str

    model_config = {"from_attributes": True}


class UserWithProfileResponse(UserResponse):
    business_profile: Optional["BusinessProfileResponse"] = None


class BusinessProfileResponse(BaseModel):
    id: str
    business_name: str
    tax_id: Optional[str]
    industry_code: str
    industry_name: str
    address: Optional[str]
    tax_threshold: float
    tier: str

    model_config = {"from_attributes": True}
