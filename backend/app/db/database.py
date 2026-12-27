from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import redact_database_url, settings


def _build_engine(database_url: str):
    if not database_url or not database_url.strip():
        raise RuntimeError("DATABASE_URL is empty or missing.")

    try:
        parsed = make_url(database_url)
    except (ArgumentError, ValueError) as exc:
        raise RuntimeError(
            f"Invalid DATABASE_URL configuration ({redact_database_url(database_url)})."
        ) from exc

    is_sqlite = parsed.drivername.lower().startswith("sqlite")
    if is_sqlite:
        engine = create_engine(
            database_url,
            connect_args={"check_same_thread": False},
            pool_pre_ping=False,
            future=True,
        )

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return engine

    # PostgreSQL (and other server-based SQL databases): configure connection pooling
    # and never pass SQLite-only connect_args or fall back to SQLite on failure.
    return create_engine(
        database_url,
        pool_pre_ping=True,
        pool_size=max(1, int(settings.db_pool_size)),
        max_overflow=max(0, int(settings.db_max_overflow)),
        pool_recycle=max(60, int(settings.db_pool_recycle_seconds)),
        pool_timeout=max(5, int(settings.db_pool_timeout_seconds)),
        future=True,
    )


engine = _build_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
