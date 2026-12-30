"""
What this file does: Loads and checks all app settings and secret keys when the server boots.
Where data comes from: Environment variables and the `.env` file.
What we do: Validates `DATABASE_URL`, `OPENAI_API_KEY`, and `HITL_REVIEW_LIMIT` ($2,500.00 default).
What we pass next: Exposes `settings` to the rest of the backend (API routes, LLM services, and rules).
"""

from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, PostgresDsn, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Application settings loaded and validated from environment variables / .env at boot."""

    model_config = SettingsConfigDict(
        env_file=(BACKEND_DIR / ".env", BACKEND_DIR.parent / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    APP_NAME: str = "ClearClaim AI"
    ENVIRONMENT: Literal["development", "staging", "production"] = "development"

    DATABASE_URL: PostgresDsn = Field(
        ...,
        description="PostgreSQL connection string (e.g. postgresql+asyncpg://user:pass@localhost:5432/clearclaim)",
    )
    READONLY_DATABASE_URL: PostgresDsn | None = Field(
        default=None,
        description="Locked-down mcp_readonly PostgreSQL connection string for AI Text-to-SQL.",
    )
    TEXT_TO_SQL_TIMEOUT_MS: int = Field(
        default=3000,
        ge=100,
        le=30000,
        description="Statement timeout in milliseconds for AI read-only SQL queries.",
    )
    OPENAI_API_KEY: SecretStr = Field(..., description="OpenAI API key")

    HITL_REVIEW_LIMIT: Decimal = Field(
        default=Decimal("2500.00"),
        gt=Decimal("0"),
        description="Payout threshold in USD above which claims pause for Senior Auditor review.",
    )

    LANGFUSE_PUBLIC_KEY: SecretStr | None = Field(
        default=None, description="Optional Langfuse public key for AI tracing"
    )
    LANGFUSE_SECRET_KEY: SecretStr | None = Field(
        default=None, description="Optional Langfuse secret key for AI tracing"
    )
    LANGFUSE_HOST: str = Field(
        default="https://cloud.langfuse.com",
        description="Langfuse server URL",
    )
    JWT_SECRET_KEY: SecretStr = Field(
        default=SecretStr("clearclaim-dev-jwt-secret-key-min-32-bytes"),
        description="HMAC secret used to verify JWT login tokens",
    )
    JWT_ALGORITHM: str = Field(
        default="HS256",
        description="JWT signing algorithm",
    )
    REDIS_URL: str = Field(
        default="redis://localhost:6379/0",
        description="Redis connection URL for semantic cache and per-tenant rate limits",
    )

    @field_validator("OPENAI_API_KEY")
    @classmethod
    def validate_openai_key(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("OPENAI_API_KEY cannot be blank.")
        return value


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings, validating .env on first load."""
    return Settings()


settings = get_settings()
