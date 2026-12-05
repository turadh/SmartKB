"""SQLAlchemy engine, sessions, and the PostgreSQL readiness probe.

The engine and session factory are created together and always share one engine.
Changing or removing DATABASE_URL drops both so a stale pool cannot be reused.
"""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_database_url

CONNECT_TIMEOUT_SECONDS = 3


class Base(DeclarativeBase):
    """Declarative base. Models register their tables by subclassing this."""


class DatabaseNotConfiguredError(RuntimeError):
    """Raised when database access is requested without DATABASE_URL."""


_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None
_bound_url: str | None = None


def _enable_sqlite_foreign_keys(dbapi_connection, _record) -> None:
    """SQLite ignores ON DELETE CASCADE unless this pragma is on for the connection."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def normalize_database_url(url: str) -> str:
    """Use the psycopg 3 driver instead of the default psycopg2 dialect."""
    if url.startswith("postgresql+psycopg://"):
        return url
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url.removeprefix("postgresql://")
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url.removeprefix("postgres://")
    return url


def _drop_cache() -> None:
    global _engine, _session_factory, _bound_url
    engine = _engine
    _engine = None
    _session_factory = None
    _bound_url = None
    if engine is not None:
        engine.dispose()


def get_engine() -> Engine:
    """Return the engine for the current DATABASE_URL, creating it lazily."""
    global _engine, _session_factory, _bound_url
    raw_url = get_database_url()
    if raw_url is None:
        _drop_cache()
        raise DatabaseNotConfiguredError(
            "DATABASE_URL is not configured. Set it to a PostgreSQL URL before using the database."
        )
    url = normalize_database_url(raw_url)
    if _engine is not None and _session_factory is not None and _bound_url == url:
        return _engine
    _drop_cache()
    engine_kwargs: dict = {"pool_pre_ping": True}
    if url.startswith("postgresql"):
        engine_kwargs["pool_timeout"] = CONNECT_TIMEOUT_SECONDS
        engine_kwargs["connect_args"] = {"connect_timeout": CONNECT_TIMEOUT_SECONDS}
    elif url.startswith("sqlite"):
        engine_kwargs["connect_args"] = {"check_same_thread": False}
    engine = create_engine(url, **engine_kwargs)
    if url.startswith("sqlite"):
        event.listen(engine, "connect", _enable_sqlite_foreign_keys)
    _engine = engine
    _bound_url = url
    _session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    return engine


def get_session_factory() -> sessionmaker[Session]:
    """Return the session factory bound to the current engine."""
    get_engine()
    if _session_factory is None:
        raise DatabaseNotConfiguredError(
            "DATABASE_URL is not configured. Set it to a PostgreSQL URL before using the database."
        )
    return _session_factory


def get_db() -> Iterator[Session]:
    """Yield one session per request and always close it."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def check_postgres() -> dict[str, bool | str]:
    """Probe PostgreSQL with SELECT 1. Failures stay inside this function."""
    if get_database_url() is None:
        _drop_cache()
        return {"configured": False, "connected": False, "status": "not_configured"}
    try:
        engine = get_engine()
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except DatabaseNotConfiguredError:
        return {"configured": False, "connected": False, "status": "not_configured"}
    except Exception:
        return {"configured": True, "connected": False, "status": "unavailable"}
    return {"configured": True, "connected": True, "status": "ok"}
