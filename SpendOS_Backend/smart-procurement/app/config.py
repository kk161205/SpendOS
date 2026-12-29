"""
Centralized configuration for Smart Procurement Platform.
All LLM model assignments are managed here to distribute
Groq API load across multiple models and avoid rate limits.
"""

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # Application
    app_name: str = "Smart Procurement Platform"
    app_version: str = "1.0.0"
    debug: bool = False
    secret_key: str

    # Database (for user management only)
    database_url: str

    # Redis (ARQ task queue broker)
    redis_url: str
    # Redis database number. Set it when the instance is shared with another app,
    # so that the two never see each other's keys. Overrides any number in the URL.
    redis_db: int | None = None

    @property
    def redis_dsn(self) -> str:
        """redis_url with redis_db applied."""
        if self.redis_db is None:
            return self.redis_url
        return urlunsplit(urlsplit(self.redis_url)._replace(path=f"/{self.redis_db}"))

    # Groq API Key
    groq_api_key: str = ""

    # SerpAPI Key (for online vendor search)
    serp_api_key: str = ""

    # JWT Settings
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    algorithm: str = "HS256"

    # Rate Limiting
    rate_limit_per_minute: int = 30

    # CORS settings
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173,https://spend-os.vercel.app"

    # Regex pattern to allow Vercel preview deployments
    cors_origins_regex: str = r"https://spend.*\.vercel\.app"

    @property
    def cors_origins_list(self) -> list[str]:
        """Convert comma-separated string to list of origins and normalize."""
        return [s.strip().rstrip("/") for s in self.allowed_origins.split(",") if s.strip()]

    # Trusted Proxy Hosts for ProxyHeadersMiddleware
    trusted_hosts: str = "127.0.0.1,spend-os-backend.onrender.com"

    @property
    def trusted_hosts_list(self) -> list[str]:
        """Convert comma-separated string to list of trusted hosts."""
        return [s.strip() for s in self.trusted_hosts.split(",") if s.strip()]

    # LLM model per workflow node (Groq). Free-tier limits are per model, so the
    # nodes that call the LLM once per vendor each get a model of their own where
    # possible. Check https://console.groq.com/docs/deprecations before changing.
    llm_vendor_discovery: str = "openai/gpt-oss-120b"
    llm_vendor_enrichment: str = "openai/gpt-oss-20b"
    llm_risk_analysis: str = "qwen/qwen3.8-27b"
    llm_reliability_analysis: str = "openai/gpt-oss-120b"
    llm_explanation: str = "openai/gpt-oss-120b"

    # LLM Temperatures
    llm_temperature_discovery: float = 0.1
    llm_temperature_enrichment: float = 0.2
    llm_temperature_risk: float = 0.0
    llm_temperature_reliability: float = 0.0
    llm_temperature_explanation: float = 0.4

    # LLM Max Tokens
    llm_max_tokens: int = 4096           # vendor discovery returns a long JSON array
    llm_max_tokens_short: int = 1500     # every other node returns a short answer

    # New (uncached) analyses each user may start in 24 hours. Every one spends
    # shared Groq and SerpAPI quota.
    daily_analysis_limit: int = 5

    # Groq's free limits for each model are 10 requests and 8,000 tokens a minute.
    # Stay a little under them. Raise these on a paid plan.
    llm_requests_per_minute: int = 9
    llm_tokens_per_minute: int = 7500

    @field_validator("database_url")
    @classmethod
    def _normalize_database_url(cls, v: str) -> str:
        """Accept a connection string pasted as-is from Neon.

        asyncpg needs its own scheme and rejects libpq's query options; SSL for
        Neon is configured in app.database.
        """
        parts = urlsplit(v)
        scheme = parts.scheme
        if scheme in ("postgres", "postgresql"):
            scheme = "postgresql+asyncpg"
        query = urlencode([
            (k, val) for k, val in parse_qsl(parts.query)
            if k not in ("sslmode", "channel_binding")
        ])
        return urlunsplit((scheme, parts.netloc, parts.path, query, parts.fragment))

    @model_validator(mode="after")
    def _validate_required_secrets(self) -> "Settings":
        """Fail fast if critical secrets are missing or empty."""
        errors: list[str] = []

        if not self.secret_key or not self.secret_key.strip():
            errors.append("SECRET_KEY is empty — required for JWT signing")
        if not self.groq_api_key or not self.groq_api_key.strip():
            errors.append("GROQ_API_KEY is missing — required for LLM inference")
        if not self.serp_api_key or not self.serp_api_key.strip():
            errors.append("SERP_API_KEY is missing — required for vendor discovery")

        if errors:
            raise ValueError(
                "\n\n❌ STARTUP ABORTED — invalid configuration:\n  • "
                + "\n  • ".join(errors)
                + "\n\nSet these in your .env file or environment variables.\n"
            )
        return self

    class Config:
        env_file = ".env"
        case_sensitive = False


@lru_cache()
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
