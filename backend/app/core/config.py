from __future__ import annotations

from pathlib import Path
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[3]
BACKEND_DIR = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = BACKEND_DIR / "financebot.db"
DEFAULT_MODEL_PATH = PROJECT_ROOT / "ml" / "artifacts" / "expense_categorizer.joblib"
DEFAULT_METRICS_PATH = PROJECT_ROOT / "ml" / "artifacts" / "metrics.json"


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
    jwt_secret_key: str = "dev-only-insecure-secret-change-in-production-min-32-chars"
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

    def validate_production_secrets(self) -> None:
        if self.environment.lower() == "production":
            if (
                not self.jwt_secret_key
                or "dev-only-insecure-secret" in self.jwt_secret_key
                or len(self.jwt_secret_key) < 32
            ):
                raise RuntimeError(
                    "JWT_SECRET_KEY must be set to a strong secret (>= 32 chars) in production."
                )


settings = Settings()
