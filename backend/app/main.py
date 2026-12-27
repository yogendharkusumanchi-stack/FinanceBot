from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api import (
    analytics,
    assistant,
    auth,
    budgets,
    categories,
    exports,
    notifications,
    recurring,
    transactions,
)
from app.core.config import settings
from app.core.redis_client import redis_backend_status
from app.db.database import Base, SessionLocal, engine
import app.models  # noqa: F401 - register ORM metadata
from app.services.merchant_matcher import seed_default_merchant_rules


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.validate_production_config()
    if not settings.is_production:
        # Ensure schema exists for fresh local SQLite development/testing.
        # Production deployments must run `alembic upgrade head` explicitly.
        Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed_default_merchant_rules(db)
    yield


app = FastAPI(
    title=settings.app_name,
    description=(
        "Personal Finance Query and Expense Categorization Assistant API "
        "(FastAPI, SQLAlchemy, spaCy, scikit-learn)."
    ),
    version=settings.app_version,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
)

app.include_router(auth.router)
app.include_router(transactions.router)
app.include_router(analytics.router)
app.include_router(categories.router)
app.include_router(assistant.router)
app.include_router(budgets.router)
app.include_router(recurring.router)
app.include_router(notifications.router)
app.include_router(exports.router)


@app.get("/")
def home():
    return {
        "message": "Personal Finance Assistant API is running!",
        "status": "success",
        "version": settings.app_version,
    }


@app.get("/health")
def health_check():
    db_status = "healthy"
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        db_status = "unavailable"
    return {
        "status": "healthy" if db_status == "healthy" else "degraded",
        "service": "finance-bot-backend",
        "database": db_status,
        "cache_backend": redis_backend_status(),
        "environment": settings.environment,
    }
