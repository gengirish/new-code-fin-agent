from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    debug: bool = False
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/quorum"
    redis_url: str = "redis://localhost:6379/0"
    api_host: str = "0.0.0.0"
    api_port: int = 8000

    clerk_secret_key: str | None = None
    clerk_jwt_issuer: str | None = None
    clerk_jwks_url: str | None = None
    clerk_jwt_key: str | None = None
    dev_auth_bypass: bool = False

    @model_validator(mode="after")
    def enable_dev_auth_bypass(self) -> "Settings":
        if self.app_env == "development" and not self.clerk_secret_key:
            self.dev_auth_bypass = True
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
