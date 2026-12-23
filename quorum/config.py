from functools import lru_cache

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def connect_args_for(url: str) -> dict[str, bool]:
    """asyncpg connect args for a database URL (Neon needs TLS)."""
    if "neon.tech" in url:
        return {"ssl": True}
    return {}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    debug: bool = False
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/quorum"
    # Owner-role URL used only by Alembic. The app connects as ``quorum_app`` (no
    # BYPASSRLS), which cannot run DDL; migrations need the role that owns the schema.
    # Unset: Alembic uses DATABASE_URL (local dev and single-role setups).
    migration_database_url: str | None = None
    # Scale-to-zero Postgres billed by compute uptime (Neon). Auto-detected from the
    # URL; set DATABASE_SERVERLESS=false to keep a warm pool on a dedicated instance.
    database_serverless: bool | None = None
    redis_url: str = "redis://localhost:6379/0"
    api_host: str = "0.0.0.0"
    api_port: int = Field(default=8000, validation_alias=AliasChoices("PORT", "API_PORT"))
    cors_origins: str = "http://localhost:3000"

    # Clerk auth — set CLERK_SECRET_KEY (+ issuer/JWKS) in production.
    # CLERK_PUBLISHABLE_KEY is optional on the API (frontend uses NEXT_PUBLIC_*).
    clerk_secret_key: str | None = None
    clerk_publishable_key: str | None = None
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

    # Customer research uploads (PDF/DOCX/TXT/MD). Without R2 credentials the storage
    # client keeps bytes under STORAGE_STUB_DIR (default: system temp) — dev/test only.
    document_max_bytes: int = 20 * 1024 * 1024
    storage_stub_dir: str | None = None

    # Langfuse LLM tracing — off unless both keys are set. LANGFUSE_BASE_URL selects
    # Langfuse Cloud (the default) or a self-hosted instance.
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_base_url: str = "https://cloud.langfuse.com"
    langfuse_sample_rate: float = 1.0
    sentry_dsn: str | None = None
    sentry_environment: str = "development"

    otel_enabled: bool = False
    otel_service_name: str = "quorum-api"
    otel_exporter_otlp_endpoint: str | None = None
    log_json: bool = False

    stripe_secret_key: str | None = None
    stripe_webhook_secret: str | None = None
    stripe_price_id_pro: str | None = None
    stripe_price_id_team: str | None = None

    cron_secret: str | None = None
    # Internal org that owns the forward track record (docs/TRACK_RECORD.md). Created by
    # scripts/track_record_setup.py; the only org where the PM step may auto-finalize.
    track_record_org_id: str | None = None
    alert_webhook_url: str | None = None
    # QA D9 (a): an autopilot run nobody reviews is auto-approved after this many hours.
    # 0 or less turns the hourly sweep off. Each auto-approval is one premium-tier PM call,
    # so a sweep approves at most AUTOPILOT_AUTO_APPROVE_MAX_PER_SWEEP runs per org.
    autopilot_auto_approve_hours: float = 24.0
    autopilot_auto_approve_max_per_sweep: int = 20

    # AgentMail — report email (same pattern as social-media-agency / CampaignForge)
    agentmail_api_key: str | None = None
    agentmail_domain: str = "agentmail.to"
    agentmail_inbox_id: str | None = None

    # Exa search (news + earnings-call transcripts). Off unless EXA_API_KEY is set.
    # EXA_NEWS_DOMAINS is a comma-separated allow-list sent as ``includeDomains``
    # for news; empty string disables the restriction.
    exa_api_key: str | None = None
    exa_news_domains: str = (
        "reuters.com,bloomberg.com,wsj.com,ft.com,cnbc.com,apnews.com,"
        "marketwatch.com,barrons.com,nytimes.com,finance.yahoo.com"
    )

    # Bring-your-own-credentials data connections (docs/DATA_CONNECTIONS.md).
    # DATA_CONNECTION_KEY is the urlsafe-base64 256-bit master key that wraps each org's
    # vendor credentials; connect/decrypt fail closed when it is missing. Rotation: set the
    # new key + a higher DATA_CONNECTION_KEY_VERSION and list old keys as "1:<key>,2:<key>".
    data_connection_key: str | None = None
    data_connection_key_version: int = 1
    data_connection_previous_keys: str | None = None
    # Registers the labeled demo vendor ("mock_vendor"). Refused in production.
    enable_mock_vendor: bool = Field(
        default=False, validation_alias=AliasChoices("QUORUM_MOCK_VENDOR", "ENABLE_MOCK_VENDOR")
    )

    # When APP_ENV=production and DEMO_FAST_RUNS=1, analysis runs use one debate/risk round.
    demo_fast_runs: bool = False

    # Default benchmark symbol for alpha computation when a ticker has no
    # recognized international suffix (see quorum.domain.benchmarks.benchmark_for).
    DEFAULT_BENCHMARK: str = "SPY"

    @field_validator("otel_enabled", "log_json", mode="before")
    @classmethod
    def _coerce_bool_flags(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on"}
        return value

    @field_validator("demo_fast_runs", mode="before")
    @classmethod
    def _coerce_demo_fast_runs(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on"}
        return value

    @field_validator("api_port", mode="before")
    @classmethod
    def _coerce_port(cls, value: object) -> object:
        if isinstance(value, str) and value.isdigit():
            return int(value)
        return value

    @field_validator("database_url", "migration_database_url", mode="before")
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
    def database_is_serverless(self) -> bool:
        if self.database_serverless is not None:
            return self.database_serverless
        return "neon.tech" in self.database_url

    @property
    def database_connect_args(self) -> dict[str, bool]:
        return connect_args_for(self.database_url)

    @property
    def alembic_database_url(self) -> str:
        return self.migration_database_url or self.database_url

    @property
    def exa_news_domain_list(self) -> list[str]:
        return [d.strip().lower() for d in self.exa_news_domains.split(",") if d.strip()]

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def clerk_configured(self) -> bool:
        return bool(self.clerk_secret_key or self.clerk_jwt_key or self.clerk_jwks_url)

    @model_validator(mode="after")
    def configure_auth(self) -> "Settings":
        if self.app_env == "production" and self.clerk_configured:
            self.dev_auth_bypass = False
        elif self.app_env == "development" and not self.clerk_configured:
            self.dev_auth_bypass = True
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
