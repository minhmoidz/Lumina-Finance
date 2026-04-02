"""
Auth Service — Registration, Login, Token management.
Registration chỉ tạo User — BusinessProfile setup qua /profile/setup (onboarding flow).
"""
from sqlalchemy import select, or_
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger

from app.models.user import User
from app.core.security import hash_password, verify_password, create_access_token, create_refresh_token, decode_token
from app.core.config import get_settings
from app.core.exceptions import BadRequestException, UnauthorizedException, ConflictException
from app.schemas.auth import RegisterRequest, LoginRequest, TokenResponse

settings = get_settings()


class AuthService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def register(self, data: RegisterRequest) -> tuple[User, TokenResponse]:
        """
        Đăng ký user mới.
        - Chỉ tạo User (không tạo BusinessProfile).
        - BusinessProfile được tạo trong /profile/setup (onboarding flow).
        - Response bao gồm onboarding_step=0 để App hiển thị màn chào mừng.
        """
        # Kiểm tra trùng
        where = (
            or_(User.phone == data.phone, User.email == data.email)
            if data.email else User.phone == data.phone
        )
        existing = (await self.db.execute(select(User).where(where))).scalar_one_or_none()
        if existing:
            raise ConflictException("Số điện thoại hoặc email đã được đăng ký")

        # Tạo user
        user = User(
            phone=data.phone,
            email=data.email,
            full_name=data.full_name,
            hashed_password=hash_password(data.password),
            onboarding_completed=False,
            onboarding_step=0,
        )
        self.db.add(user)
        await self.db.flush()

        tokens = self._create_tokens(user)
        logger.info(f"User registered: {user.phone} (id={user.id})")
        return user, tokens

    async def login(self, data: LoginRequest) -> tuple[User, TokenResponse]:
        """Xác thực và trả token. Response bao gồm onboarding_completed để App routing đúng màn."""
        stmt = select(User).where(User.phone == data.phone)
        user = (await self.db.execute(stmt)).scalar_one_or_none()

        if user is None or not verify_password(data.password, user.hashed_password):
            raise UnauthorizedException("Số điện thoại hoặc mật khẩu không đúng")

        if not user.is_active:
            raise UnauthorizedException("Tài khoản đã bị vô hiệu hóa")

        tokens = self._create_tokens(user)
        logger.info(f"User logged in: {user.phone} (onboarding={user.onboarding_completed})")
        return user, tokens

    async def refresh_token(self, refresh_token: str) -> TokenResponse:
        """Cấp access_token mới từ refresh_token còn hạn."""
        payload = decode_token(refresh_token)
        if payload is None or payload.get("type") != "refresh":
            raise UnauthorizedException("Refresh token không hợp lệ hoặc hết hạn")

        user_id = payload.get("sub")
        user = await self.db.get(User, user_id)
        if user is None or not user.is_active:
            raise UnauthorizedException("Tài khoản không tồn tại hoặc đã bị vô hiệu hóa")

        return self._create_tokens(user)

    def _create_tokens(self, user: User) -> TokenResponse:
        token_data = {"sub": user.id, "phone": user.phone}
        access = create_access_token(token_data)
        refresh = create_refresh_token(token_data)
        return TokenResponse(
            access_token=access,
            refresh_token=refresh,
            expires_in=settings.access_token_expire_minutes * 60,
        )
