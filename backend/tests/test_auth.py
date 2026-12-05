"""Auth contract tests. They use SQLite and never call a real network."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.db as db
from app.db import Base, get_db
from app.main import app
from app.models.user import User

EMAIL = "ada@example.com"
PASSWORD = "password12"


@pytest.fixture
def auth_client(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[TestClient, sessionmaker[Session]]]:
    monkeypatch.setenv("JWT_SECRET", "test-secret-key-at-least-32-bytes")
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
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
        yield client, factory
    app.dependency_overrides.clear()
    engine.dispose()


def test_register_stores_hash_not_password(auth_client: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, factory = auth_client

    response = client.post("/auth/register", json={"email": EMAIL, "password": PASSWORD})

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == EMAIL
    assert body["role"] == "agent"
    assert "password" not in body
    assert "password_hash" not in body

    session = factory()
    user = session.scalar(select(User).where(User.email == EMAIL))
    assert user is not None
    assert user.password_hash != PASSWORD
    assert user.password_hash.startswith("$2")
    session.close()


def test_register_duplicate_email_is_conflict(auth_client: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _factory = auth_client
    first = client.post("/auth/register", json={"email": EMAIL, "password": PASSWORD})
    second = client.post("/auth/register", json={"email": "Ada@Example.com", "password": PASSWORD})

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["detail"] == "邮箱已注册"


def test_login_returns_token(auth_client: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _factory = auth_client
    client.post("/auth/register", json={"email": EMAIL, "password": PASSWORD})

    response = client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD})

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert isinstance(body["access_token"], str) and body["access_token"]


def test_login_wrong_password_is_unauthorized(auth_client: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _factory = auth_client
    client.post("/auth/register", json={"email": EMAIL, "password": PASSWORD})

    response = client.post("/auth/login", json={"email": EMAIL, "password": "wrong-password"})

    assert response.status_code == 401
    assert response.json()["detail"] == "邮箱或密码不正确"


def test_login_unknown_email_uses_the_same_error(auth_client: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _factory = auth_client

    response = client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD})

    assert response.status_code == 401
    assert response.json()["detail"] == "邮箱或密码不正确"


def test_me_without_token_is_unauthorized(auth_client: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _factory = auth_client

    response = client.get("/auth/me")

    assert response.status_code == 401


def test_me_with_token_returns_user(auth_client: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _factory = auth_client
    client.post("/auth/register", json={"email": EMAIL, "password": PASSWORD})
    token = client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD}).json()["access_token"]

    response = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json()["email"] == EMAIL
    assert "password_hash" not in response.json()


def test_me_with_bad_token_is_unauthorized(auth_client: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _factory = auth_client

    response = client.get("/auth/me", headers={"Authorization": "Bearer not-a-jwt"})

    assert response.status_code == 401


def test_short_password_is_rejected(auth_client: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _factory = auth_client

    response = client.post("/auth/register", json={"email": EMAIL, "password": "short"})

    assert response.status_code == 422


def test_users_migration_creates_users_table(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    database_file = tmp_path / "auth.sqlite"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database_file.as_posix()}")
    db._drop_cache()
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))

    try:
        command.upgrade(config, "0002_users")
        engine = db.get_engine()
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        tables = set(inspect(engine).get_table_names())
    finally:
        db._drop_cache()

    assert "users" in tables
    assert "alembic_version" in tables
    assert "chunks" not in tables
