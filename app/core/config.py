"""
RevTax Backend — Core Configuration
"""
from pydantic_settings import BaseSettings
from pydantic import Field
from functools import lru_cache


class Settings(BaseSettings):
    # ─── App ─────────────────────────────────────────
    app_name: str = "revtax-api"
    app_version: str = "1.0.0"
    debug: bool = False
    secret_key: str = "change-me"
    allowed_origins: str = "http://localhost:3000"

    @property
    def allowed_origins_list(self) -> list[str]:
        """Parse comma-separated ALLOWED_ORIGINS string into list."""
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    # ─── Database ────────────────────────────────────
    database_url: str = "postgresql+asyncpg://revtax:revtax_secret@localhost:5432/revtax"
    database_echo: bool = False

    # ─── Redis ───────────────────────────────────────
    redis_url: str = "redis://localhost:6379/0"

    # ─── JWT ─────────────────────────────────────────
    jwt_secret_key: str = "change-me-jwt"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7

    # ─── S3 / MinIO ─────────────────────────────────
    s3_endpoint_url: str = "http://localhost:9000"
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = "minioadmin"
    s3_bucket_name: str = "revtax"
    s3_region: str = "us-east-1"

    # ─── Celery ──────────────────────────────────────
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    # ─── Sentry ──────────────────────────────────────
    sentry_dsn: str = ""

    # ─── AI (Google Gemini) ──────────────────────────
    gemini_api_key: str = ""

    # ─── Bank Webhook Integration ────────────────────
    app_base_url: str = "http://localhost:8000"  # Public URL for webhook callbacks
    casso_api_key: str = ""
    casso_webhook_secret: str = ""  # For HMAC signature verification
    sepay_api_key: str = ""

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}


@lru_cache
def get_settings() -> Settings:
    return Settings()
