"""Shared SQLite client for API tests."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401  registers every table before create_all
from app.db import Base, get_db
from app.main import app
from app.models.user import User
from app.rate_limit import reset_rate_limits
from app.security import create_access_token, hash_password

PASSWORD = "password12"


@dataclass
class Api:
    client: TestClient
    factory: sessionmaker[Session]
    upload_dir: Path


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Api]:
    monkeypatch.setenv("JWT_SECRET", "test-secret-key-at-least-32-bytes")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("EMBEDDING_DIMENSIONS", "4")
    monkeypatch.setenv("RATE_LIMIT_REQUESTS", "100")
    monkeypatch.setenv("RATE_LIMIT_WINDOW_SECONDS", "60")
    monkeypatch.setenv("SMARTKB_SYNC_JOBS", "1")
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    reset_rate_limits()

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_connection, _record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_get_db() -> Iterator[Session]:
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield Api(client=client, factory=factory, upload_dir=tmp_path / "uploads")
    app.dependency_overrides.clear()
    reset_rate_limits()
    engine.dispose()


def add_user(factory: sessionmaker[Session], email: str, role: str) -> str:
    session = factory()
    user = User(email=email, password_hash=hash_password(PASSWORD), role=role)
    session.add(user)
    session.commit()
    token = create_access_token(user.id, user.role)
    session.close()
    return token


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
