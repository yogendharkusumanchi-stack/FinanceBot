from __future__ import annotations

import ipaddress
from pathlib import Path
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[3]
BACKEND_DIR = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = BACKEND_DIR / "financebot.db"
DEFAULT_MODEL_PATH = PROJECT_ROOT / "ml" / "artifacts" / "expense_categorizer.joblib"
DEFAULT_METRICS_PATH = PROJECT_ROOT / "ml" / "artifacts" / "metrics.json"

DEV_DEFAULT_JWT_SECRET = "dev-only-insecure-secret-change-in-production-min-32-chars"
MIN_PRODUCTION_JWT_SECRET_LENGTH = 48
MIN_PRODUCTION_JWT_UNIQUE_CHARS = 12

_PLACEHOLDER_SECRET_MARKERS = (
    "dev-only",
    "insecure-secret",
    "replace-with",
    "change-in-production",
    "change-me",
    "changeme",
    "your-secret",
    "your_secret",
    "placeholder",
    "example-secret",
    "example_secret",
    "dummy-secret",
    "test-secret",
    "sample-secret",
    "default-secret",
    "super-secret",
    "secret-key-here",
    "insert-secret",
    "generate-a-strong",
    "at-least-32-characters",
    "at-least-48-characters",
)

_PREDICTABLE_SECRET_SUBSTRINGS = (
    "0123456789abcdef",
    "0123456789",
    "abcdefghij",
    "qwertyuiop",
    "asdfghjkl",
    "password123",
)


def _is_repeating_pattern(value: str) -> bool:
    """Return True if value is formed by repeating a short period (< len/2)."""
    n = len(value)
    if n == 0:
        return True
    max_period = min(24, n // 2)
    for period in range(1, max_period + 1):
        chunk = value[:period]
        if (chunk * ((n // period) + 1))[:n] == value:
            return True
    return False


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Personal Finance Assistant"
    app_version: str = "1.0.0"
    environment: str = "development"

    # Database: SQLite for local dev, PostgreSQL for production (Supabase / Render)
    database_url: str = f"sqlite:///{DEFAULT_DB_PATH}"

    # Authentication / JWT
    jwt_secret_key: str = Field(default=DEV_DEFAULT_JWT_SECRET, repr=False)
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 1440  # 24 hours

    # CORS (comma-separated origins)
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"

    # NLP / ML settings
    ml_model_path: str = str(DEFAULT_MODEL_PATH)
    ml_metrics_path: str = str(DEFAULT_METRICS_PATH)
    categorization_confidence_threshold: float = 0.55

    # CSV upload guardrails
    max_csv_upload_bytes: int = 5 * 1024 * 1024  # 5 MB
    max_csv_rows: int = 10000

    # Locale defaults
    default_timezone: str = "Asia/Kolkata"
    default_currency: str = "INR"

    # Optional Redis (rate limiting + assistant context; falls back to in-memory locally)
    redis_url: str | None = None
    assistant_context_ttl_seconds: int = 1800  # 30 minutes

    # Configurable API rate limits (requests per 60s window)
    rate_limit_enabled: bool = True
    rate_limit_window_seconds: int = 60
    rate_limit_auth_per_minute: int = 20
    rate_limit_assistant_per_minute: int = 40
    rate_limit_categorize_per_minute: int = 60
    rate_limit_export_per_minute: int = 20

    # Proxy header trust configuration (secure default: do NOT trust X-Forwarded-For)
    trust_proxy_headers: bool = False
    trusted_proxy_ips: str = ""  # Comma-separated IPs or CIDRs (e.g. "127.0.0.1,10.0.0.0/8")
    trusted_proxy_hop_count: int = 1

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        if not value:
            return f"sqlite:///{DEFAULT_DB_PATH}"
        if value.startswith("postgres://"):
            return value.replace("postgres://", "postgresql+psycopg://", 1)
        if value.startswith("postgresql://") and "+psycopg" not in value:
            return value.replace("postgresql://", "postgresql+psycopg://", 1)
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def trusted_proxy_networks(self) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
        networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
        for raw in self.trusted_proxy_ips.split(","):
            entry = raw.strip()
            if not entry:
                continue
            try:
                networks.append(ipaddress.ip_network(entry, strict=False))
            except ValueError:
                continue
        return networks

    def validate_production_secrets(self) -> None:
        if self.environment.strip().lower() != "production":
            return

        secret = (self.jwt_secret_key or "").strip()
        if not secret:
            raise RuntimeError(
                "JWT_SECRET_KEY is required in production and must be a strong random secret (>= 48 characters)."
            )

        lower = secret.lower()
        if secret == DEV_DEFAULT_JWT_SECRET or any(
            marker in lower for marker in _PLACEHOLDER_SECRET_MARKERS
        ):
            raise RuntimeError(
                "JWT_SECRET_KEY must not be a default development or placeholder value in production."
            )

        if len(secret) < MIN_PRODUCTION_JWT_SECRET_LENGTH:
            raise RuntimeError(
                f"JWT_SECRET_KEY must be at least {MIN_PRODUCTION_JWT_SECRET_LENGTH} characters long in production."
            )

        if (
            len(set(secret)) < MIN_PRODUCTION_JWT_UNIQUE_CHARS
            or _is_repeating_pattern(secret)
            or any(pattern in lower for pattern in _PREDICTABLE_SECRET_SUBSTRINGS)
        ):
            raise RuntimeError(
                "JWT_SECRET_KEY appears too weak or predictable for production. "
                "Generate one with: python -c \"import secrets; print(secrets.token_urlsafe(48))\""
            )

    @model_validator(mode="after")
    def _enforce_production_config(self) -> "Settings":
        self.validate_production_secrets()
        return self


settings = Settings()
