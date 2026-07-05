from functools import lru_cache

from pydantic import AliasChoices, Field, field_validator, model_validator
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
    api_port: int = Field(default=8000, validation_alias=AliasChoices("PORT", "API_PORT"))
    cors_origins: str = "http://localhost:3000"

    clerk_secret_key: str | None = None
    clerk_jwt_issuer: str | None = None
    clerk_jwks_url: str | None = None
    clerk_jwt_key: str | None = None
    dev_auth_bypass: bool = False

    r2_account_id: str | None = None
    r2_bucket: str | None = None
    r2_access_key_id: str | None = None
    r2_secret_access_key: str | None = None
    r2_endpoint_url: str | None = None

    report_url_ttl_seconds: int = 3600

    langsmith_api_key: str | None = None
    langsmith_project: str = "quorum"
    sentry_dsn: str | None = None
    sentry_environment: str = "development"

    @field_validator("api_port", mode="before")
    @classmethod
    def _coerce_port(cls, value: object) -> object:
        if isinstance(value, str) and value.isdigit():
            return int(value)
        return value

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        url = value.strip()
        if url.startswith("postgresql://"):
            url = "postgresql+asyncpg://" + url.removeprefix("postgresql://")
        if "?" in url:
            base, query = url.split("?", 1)
            kept = [
                part
                for part in query.split("&")
                if part and not part.startswith(("sslmode=", "channel_binding="))
            ]
            url = base + ("?" + "&".join(kept) if kept else "")
        return url

    @property
    def database_connect_args(self) -> dict[str, bool]:
        if "neon.tech" in self.database_url:
            return {"ssl": True}
        return {}

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @model_validator(mode="after")
    def enable_dev_auth_bypass(self) -> "Settings":
        if self.app_env == "development" and not self.clerk_secret_key:
            self.dev_auth_bypass = True
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
