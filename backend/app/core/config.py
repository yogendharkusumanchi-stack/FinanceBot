from __future__ import annotations

import ipaddress
from pathlib import Path
from urllib.parse import urlsplit
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


PROJECT_ROOT = Path(__file__).resolve().parents[3]
BACKEND_DIR = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = (BACKEND_DIR / "financebot.db").resolve()
DEFAULT_DB_URL = f"sqlite:///{DEFAULT_DB_PATH.as_posix()}"
DEFAULT_DEV_CORS_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "0.0.0.0", "::1"})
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


def _resolve_sqlite_url(url: str) -> str:
    """Resolve relative SQLite file URLs against BACKEND_DIR so cwd never changes the DB."""
    scheme_sep = ":///"
    if scheme_sep not in url:
        # Handles 'sqlite://' and 'sqlite:' (in-memory)
        return url

    prefix, remainder = url.split(scheme_sep, 1)
    if "?" in remainder:
        path_part, query_part = remainder.split("?", 1)
        query_suffix = f"?{query_part}"
    else:
        path_part, query_suffix = remainder, ""

    if not path_part or path_part == ":memory:":
        return url

    # Already an absolute POSIX path (e.g. sqlite:////abs/path.db -> path_part starts with '/')
    # or Windows drive path (e.g. sqlite:///C:/path.db -> path_part[1] == ':')
    if path_part.startswith("/") or (len(path_part) >= 2 and path_part[1] == ":"):
        return url

    resolved = (BACKEND_DIR / path_part).resolve()
    return f"{prefix}:///{resolved.as_posix()}{query_suffix}"


def redact_database_url(url: str | None) -> str:
    """Return a safe-to-log database URL with any password masked."""
    if not url or not url.strip():
        return "<unset>"
    try:
        return make_url(url.strip()).render_as_string(hide_password=True)
    except (ArgumentError, ValueError):
        return "<invalid-database-url>"


def redact_redis_url(url: str | None) -> str:
    """Return a safe-to-log Redis URL with any credentials masked."""
    if not url or not url.strip():
        return "<unset>"
    try:
        parsed = urlsplit(url.strip())
        scheme = parsed.scheme.lower()
        if scheme not in ("redis", "rediss") or not parsed.hostname:
            return "<invalid-redis-url>"
        host = parsed.hostname
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        port = f":{parsed.port}" if parsed.port is not None else ""
        auth = "***@" if (parsed.username is not None or parsed.password is not None) else ""
        path = parsed.path or ""
        return f"{scheme}://{auth}{host}{port}{path}"
    except ValueError:
        return "<invalid-redis-url>"


def _validate_redis_url(raw_url: str) -> None:
    """Validate optional REDIS_URL without ever echoing credentials."""
    url = raw_url.strip()
    if not url:
        return
    if "<" in url or ">" in url:
        raise RuntimeError("REDIS_URL must not contain placeholder angle brackets.")
    try:
        parsed = urlsplit(url)
        scheme = parsed.scheme.lower()
        port = parsed.port
    except ValueError as exc:
        raise RuntimeError("REDIS_URL contains an invalid port or URL syntax.") from exc
    if scheme not in ("redis", "rediss"):
        raise RuntimeError("REDIS_URL must use redis:// or rediss:// scheme.")
    if not parsed.hostname:
        raise RuntimeError("REDIS_URL must include a hostname.")
    if parsed.hostname.upper() == "HOST" or parsed.password == "PASSWORD":
        raise RuntimeError("REDIS_URL must not use placeholder host or password values.")
    _ = port


def _validate_cors_origin(raw_origin: str, *, is_production: bool) -> str:
    """Validate and normalize a single CORS origin string (scheme://host[:port])."""
    origin = raw_origin.strip()
    if not origin:
        raise RuntimeError("CORS_ORIGINS must not contain empty entries.")
    if "*" in origin or origin.lower() == "null":
        raise RuntimeError("CORS_ORIGINS must not contain wildcard ('*') or 'null' origins.")

    parsed = urlsplit(origin)
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        raise RuntimeError("CORS_ORIGINS entries must use http:// or https:// scheme.")
    if not parsed.netloc or not parsed.hostname:
        raise RuntimeError("CORS_ORIGINS entries must be valid origins (scheme://host[:port]).")
    if parsed.username is not None or parsed.password is not None:
        raise RuntimeError("CORS_ORIGINS entries must not include credentials.")
    if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise RuntimeError("CORS_ORIGINS entries must not include paths, query strings, or fragments.")

    # Touch parsed.port to reject malformed ports (e.g. ":abc" or out-of-range)
    try:
        port = parsed.port
    except ValueError as exc:
        raise RuntimeError("CORS_ORIGINS entry contains an invalid port.") from exc

    hostname = parsed.hostname.lower()
    if is_production:
        if scheme != "https":
            raise RuntimeError("Production CORS_ORIGINS entries must use https://.")
        if hostname in _LOCAL_HOSTS or hostname.endswith(".localhost"):
            raise RuntimeError("Production CORS_ORIGINS must not include localhost or loopback origins.")

    if ":" in hostname and not hostname.startswith("["):
        host_fmt = f"[{hostname}]"
    else:
        host_fmt = hostname
    port_suffix = f":{port}" if port is not None else ""
    return f"{scheme}://{host_fmt}{port_suffix}"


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
    database_url: str = Field(default=DEFAULT_DB_URL, repr=False)
    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_pool_recycle_seconds: int = 1800
    db_pool_timeout_seconds: int = 30

    # Authentication / JWT
    jwt_secret_key: str = Field(default=DEV_DEFAULT_JWT_SECRET, repr=False)
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 1440  # 24 hours

    # CORS (comma-separated explicit origins; defaults to local dev origins outside production)
    cors_origins: str = ""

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

    # Optional Redis (shared rate limiting + assistant context; falls back to in-memory locally)
    redis_url: str | None = Field(default=None, repr=False)
    redis_connect_timeout_seconds: float = 1.5
    redis_socket_timeout_seconds: float = 1.5
    redis_retry_cooldown_seconds: float = 30.0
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
    def normalize_database_url(cls, value: str | None) -> str:
        if value is None:
            return ""
        if not isinstance(value, str):
            return ""
        cleaned = value.strip()
        if not cleaned:
            return ""
        if cleaned.startswith("postgres://"):
            return cleaned.replace("postgres://", "postgresql+psycopg://", 1)
        if cleaned.startswith("postgresql://") and "+psycopg" not in cleaned:
            return cleaned.replace("postgresql://", "postgresql+psycopg://", 1)
        if cleaned.startswith("sqlite"):
            return _resolve_sqlite_url(cleaned)
        return cleaned

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() == "production"

    @property
    def is_sqlite_database(self) -> bool:
        return self.database_url.strip().lower().startswith("sqlite")

    @property
    def cors_origin_list(self) -> list[str]:
        raw = (self.cors_origins or "").strip()
        if not raw:
            return []
        return [
            _validate_cors_origin(o, is_production=self.is_production)
            for o in raw.split(",")
            if o.strip()
        ]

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

    def validate_production_database(self) -> None:
        if not self.is_production:
            return

        url_str = (self.database_url or "").strip()
        if not url_str:
            raise RuntimeError(
                "DATABASE_URL is required in production and must point to a PostgreSQL database."
            )

        if url_str.lower().startswith("sqlite"):
            raise RuntimeError(
                "SQLite is not supported in production. Configure DATABASE_URL with a PostgreSQL connection string."
            )

        try:
            parsed = make_url(url_str)
        except (ArgumentError, ValueError) as exc:
            raise RuntimeError(
                "DATABASE_URL is not a valid PostgreSQL connection string."
            ) from exc

        if not parsed.drivername.lower().startswith("postgresql"):
            raise RuntimeError(
                "Production DATABASE_URL must use a PostgreSQL dialect (postgresql+psycopg://...)."
            )

        if not parsed.host or not parsed.database:
            raise RuntimeError(
                "Production DATABASE_URL must include both a host and database name."
            )

        if parsed.host.upper() == "HOST" or parsed.password == "PASSWORD":
            raise RuntimeError(
                "Production DATABASE_URL must not use placeholder host or password values."
            )

    def validate_production_cors(self) -> None:
        raw = (self.cors_origins or "").strip()
        if self.is_production and not raw:
            raise RuntimeError(
                "CORS_ORIGINS is required in production and must list explicit https:// frontend origin(s)."
            )
        if not raw:
            return
        entries = [part.strip() for part in raw.split(",")]
        non_empty = [part for part in entries if part]
        if self.is_production and not non_empty:
            raise RuntimeError(
                "CORS_ORIGINS is required in production and must list explicit https:// frontend origin(s)."
            )
        for origin in non_empty:
            _validate_cors_origin(origin, is_production=self.is_production)

    def validate_redis_config(self) -> None:
        raw = (self.redis_url or "").strip()
        if raw:
            _validate_redis_url(raw)
        if self.redis_connect_timeout_seconds <= 0 or self.redis_socket_timeout_seconds <= 0:
            raise RuntimeError("Redis timeout settings must be greater than zero.")
        if self.redis_retry_cooldown_seconds < 0:
            raise RuntimeError("REDIS_RETRY_COOLDOWN_SECONDS must be non-negative.")

    def validate_production_config(self) -> None:
        self.validate_production_secrets()
        self.validate_production_database()
        self.validate_production_cors()
        if self.is_production:
            self.validate_redis_config()

    @model_validator(mode="after")
    def _enforce_production_config(self) -> "Settings":
        if not self.is_production:
            if not (self.database_url or "").strip():
                self.database_url = DEFAULT_DB_URL
            if not (self.cors_origins or "").strip():
                self.cors_origins = DEFAULT_DEV_CORS_ORIGINS
        self.validate_production_config()
        return self


settings = Settings()
