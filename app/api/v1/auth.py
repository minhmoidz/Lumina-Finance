"""
Auth API — Login, Register, Token Refresh
"""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.schemas.auth import (
    LoginRequest, RegisterRequest, TokenResponse,
    RefreshTokenRequest, UserResponse, UserWithProfileResponse,
)
from app.schemas.common import APIResponse
from app.services.auth_service import AuthService
from app.models.user import User

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", response_model=APIResponse[dict])
async def register(data: RegisterRequest, db: AsyncSession = Depends(get_db)):
    """Register a new user account."""
    service = AuthService(db)
    user, tokens = await service.register(data)
    return APIResponse(
        data={
            "user": UserResponse.model_validate(user).model_dump(),
            "tokens": tokens.model_dump(),
        },
        message="Registration successful",
    )


@router.post("/login", response_model=APIResponse[dict])
async def login(data: LoginRequest, db: AsyncSession = Depends(get_db)):
    """Login with phone + password."""
    service = AuthService(db)
    user, tokens = await service.login(data)
    return APIResponse(
        data={
            "user": UserResponse.model_validate(user).model_dump(),
            "tokens": tokens.model_dump(),
        },
        message="Login successful",
    )


@router.post("/refresh", response_model=APIResponse[TokenResponse])
async def refresh_token(data: RefreshTokenRequest, db: AsyncSession = Depends(get_db)):
    """Refresh access token."""
    service = AuthService(db)
    tokens = await service.refresh_token(data.refresh_token)
    return APIResponse(data=tokens, message="Token refreshed")


@router.get("/me", response_model=APIResponse[UserResponse])
async def get_me(current_user: User = Depends(get_current_user)):
    """Get current user profile."""
    return APIResponse(data=UserResponse.model_validate(current_user))
