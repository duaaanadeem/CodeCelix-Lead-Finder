"""Environment settings and configuration.

Loaded from environment variables or .env file.
OWNER: Muhammad Ali (Database & Auth)
"""

from functools import lru_cache
from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Server
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    ENVIRONMENT: str = "development"
    LOG_LEVEL: str = "info"

    # Database (PostgreSQL 16)
    DATABASE_URL: str = Field(
        default="postgresql://postgres:password123@localhost:5432/leadfinder"
    )
    DB_POOL_MIN_SIZE: int = 5
    DB_POOL_MAX_SIZE: int = 20

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # JWT & Authentication (Owner: Muhammad Ali)
    AUTH_SECRET: str = "dev-auth-secret-change-in-production-codecelix-lead-finder-2026"
    REFRESH_SECRET: str = "dev-refresh-secret-change-in-production-codecelix-lead-finder-2026"
    JWT_ALGORITHM: str = "HS256"
    AUTH_TOKEN_LIFE: int = 900          # 15 minutes (seconds)
    REFRESH_TOKEN_LIFE: int = 604800    # 7 days (seconds)
    MAX_FAILED_LOGINS: int = 5          # Lock after 5 failed attempts
    ACCOUNT_LOCKOUT_MINUTES: int = 15

    # Object Storage (S3-compatible)
    S3_ENDPOINT_URL: str | None = None
    S3_REGION: str = "us-east-1"
    S3_BUCKET_NAME: str = "lead-finder-evidence"
    S3_ACCESS_KEY_ID: str | None = None
    S3_SECRET_ACCESS_KEY: str | None = None

    # Discovery Providers
    DISCOVERY_PROVIDERS: str = "auto"
    GOOGLE_PLACES_API_KEY: str | None = None
    OVERPASS_API_URL: str = "https://overpass-api.de/api/interpreter"
    YELP_API_KEY: str | None = None
    COMPANIES_HOUSE_API_KEY: str | None = None

    # Email / SMTP Verification & Password Reset
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USERNAME: str | None = None
    SMTP_PASSWORD: str | None = None
    SMTP_FROM_EMAIL: str | None = None
    SMTP_FROM_NAME: str = "CodeCelix Lead Finder"
    SMTP_USE_TLS: bool = True
    APP_BASE_URL: str = "http://localhost:3000"
    REQUIRE_EMAIL_VERIFICATION: bool = False

    # Browser Inspector
    PLAYWRIGHT_HEADLESS: bool = True
    INSPECTOR_TIMEOUT_SECONDS: int = 45
    INSPECTOR_CONCURRENT_LIMIT: int = 5


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
