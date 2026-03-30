"""
Auth Service — Registration, Login, Token management
"""
from sqlalchemy import select, or_
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger

from app.models.user import User
from app.models.business_profile import BusinessProfile
from app.core.security import hash_password, verify_password, create_access_token, create_refresh_token, decode_token
from app.core.config import get_settings
from app.core.exceptions import BadRequestException, UnauthorizedException, ConflictException
from app.schemas.auth import RegisterRequest, LoginRequest, TokenResponse

settings = get_settings()


class AuthService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def register(self, data: RegisterRequest) -> tuple[User, TokenResponse]:
        """Register a new user + optionally create business profile."""
        # Check duplicate
        stmt = select(User).where(
            or_(User.phone == data.phone, User.email == data.email) if data.email
            else User.phone == data.phone
        )
        existing = (await self.db.execute(stmt)).scalar_one_or_none()
        if existing:
            raise ConflictException("Phone number or email already registered")

        # Create user
        user = User(
            phone=data.phone,
            email=data.email,
            full_name=data.full_name,
            hashed_password=hash_password(data.password),
        )
        self.db.add(user)
        await self.db.flush()

        # Create business profile if provided
        if data.business_name:
            profile = BusinessProfile(
                user_id=user.id,
                business_name=data.business_name,
                industry_code=data.industry_code or "56",
                industry_name="Dịch vụ ăn uống",
            )
            self.db.add(profile)
            await self.db.flush()

        # Generate tokens
        tokens = self._create_tokens(user)
        logger.info(f"User registered: {user.phone}")
        return user, tokens

    async def login(self, data: LoginRequest) -> tuple[User, TokenResponse]:
        """Authenticate user and return tokens."""
        stmt = select(User).where(User.phone == data.phone)
        user = (await self.db.execute(stmt)).scalar_one_or_none()

        if user is None or not verify_password(data.password, user.hashed_password):
            raise UnauthorizedException("Invalid phone number or password")

        if not user.is_active:
            raise UnauthorizedException("Account is deactivated")

        tokens = self._create_tokens(user)
        logger.info(f"User logged in: {user.phone}")
        return user, tokens

    async def refresh_token(self, refresh_token: str) -> TokenResponse:
        """Generate new access token from refresh token."""
        payload = decode_token(refresh_token)
        if payload is None or payload.get("type") != "refresh":
            raise UnauthorizedException("Invalid refresh token")

        user_id = payload.get("sub")
        user = await self.db.get(User, user_id)
        if user is None or not user.is_active:
            raise UnauthorizedException("User not found or deactivated")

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
