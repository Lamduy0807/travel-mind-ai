"""Application settings, read from the environment and the local .env file."""

import uuid
from decimal import Decimal
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

Effort = Literal["low", "medium", "high", "xhigh", "max"]


# The only user until login is added (T5.1).
LOCAL_USER = uuid.UUID("00000000-0000-0000-0000-000000000001")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Not "localhost": Windows tries IPv6 first, which adds seconds to every connection.
    redis_url: str = "redis://127.0.0.1:6379/0"
    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432
    postgres_user: str = "travelmind"
    postgres_password: SecretStr
    postgres_db: str = "travelmind"

    anthropic_api_key: SecretStr | None = None
    llm_model: str = "claude-haiku-5-5"
    llm_effort: Effort = "medium"
    llm_timeout_seconds: float = Field(default=90, gt=0, le=600)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    # What one user may spend in 24 hours.
    daily_spend_limit_usd: Decimal = Field(default=Decimal("0.40"), ge=0)

    def database_url(self) -> URL:
        return URL.create(
            "postgresql+asyncpg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )
