"""Application settings, read from the environment and the local .env file."""

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Not "localhost": Windows tries IPv6 first, which adds seconds to every connection.
    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432
    postgres_user: str = "travelmind"
    postgres_password: SecretStr
    postgres_db: str = "travelmind"

    def database_url(self) -> URL:
        return URL.create(
            "postgresql+asyncpg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )
