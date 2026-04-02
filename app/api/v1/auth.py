"""
Auth API — Login, Register, Token Refresh
"""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.schemas.auth import (
    LoginRequest, RegisterRequest, TokenResponse,
    RefreshTokenRequest, UserResponse,
    RegisterResponse, LoginResponse,
)
from app.schemas.common import APIResponse
from app.services.auth_service import AuthService
from app.models.user import User

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", summary="Đăng ký tài khoản mới")
async def register(data: RegisterRequest, db: AsyncSession = Depends(get_db)):
    """
    Đăng ký tài khoản mới.

    **Lưu ý:** Chỉ tạo User — chưa tạo hồ sơ hộ KD.
    Sau đăng ký, App phải gọi `POST /profile/setup` để hoàn thành Onboarding.

    Response bao gồm `next_step: "setup_profile"` để App routing đến màn Onboarding.
    """
    service = AuthService(db)
    user, tokens = await service.register(data)
    await db.commit()

    return APIResponse(
        success=True,
        message=f"Đăng ký thành công! Chào mừng {user.full_name} đến với RevTax 🎉",
        data={
            "user": UserResponse.model_validate(user).model_dump(),
            "tokens": tokens.model_dump(),
            "onboarding_completed": False,
            "onboarding_step": 0,
            "next_step": "setup_profile",
            "welcome_message": (
                f"Xin chào {user.full_name}! "
                "RevTax sẽ giúp bạn tự động tính thuế và quản lý tài chính hộ kinh doanh. "
                "Hãy bắt đầu bằng cách khai báo thông tin ngành nghề của bạn."
            ),
        },
    )


@router.post("/login", summary="Đăng nhập")
async def login(data: LoginRequest, db: AsyncSession = Depends(get_db)):
    """
    Đăng nhập bằng số điện thoại + mật khẩu.

    Response bao gồm `onboarding_completed` để App routing đúng màn:
    - `false` → màn Onboarding (chưa setup hộ KD)
    - `true` → Dashboard
    """
    service = AuthService(db)
    user, tokens = await service.login(data)

    next_step = "dashboard" if user.onboarding_completed else "setup_profile"

    return APIResponse(
        success=True,
        message="Đăng nhập thành công",
        data={
            "user": UserResponse.model_validate(user).model_dump(),
            "tokens": tokens.model_dump(),
            "onboarding_completed": user.onboarding_completed,
            "onboarding_step": user.onboarding_step,
            "next_step": next_step,
        },
    )


@router.post("/refresh", summary="Làm mới access token")
async def refresh_token(data: RefreshTokenRequest, db: AsyncSession = Depends(get_db)):
    """Cấp access_token mới từ refresh_token còn hạn."""
    service = AuthService(db)
    tokens = await service.refresh_token(data.refresh_token)
    return APIResponse(success=True, data=tokens, message="Token đã được làm mới")


@router.get("/me", summary="Thông tin user hiện tại")
async def get_me(current_user: User = Depends(get_current_user)):
    """Trả thông tin user hiện tại bao gồm onboarding_step."""
    return APIResponse(success=True, data=UserResponse.model_validate(current_user))
