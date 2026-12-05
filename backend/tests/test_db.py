"""Unit tests for the database cache, probe, and get_db(). No network."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import text

import app.db as db
from app.db import (
    DatabaseNotConfiguredError,
    check_postgres,
    get_db,
    get_engine,
    get_session_factory,
)


@pytest.fixture(autouse=True)
def reset_database_cache() -> Iterator[None]:
    db._drop_cache()
    yield
    db._drop_cache()


def test_session_factory_follows_engine_and_url_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://127.0.0.1/one")
    engine_one = get_engine()
    factory_one = get_session_factory()
    assert factory_one.kw["bind"] is engine_one

    monkeypatch.setenv("DATABASE_URL", "postgresql://127.0.0.1/two")
    engine_two = get_engine()
    factory_two = get_session_factory()

    assert engine_two is not engine_one
    assert factory_two is not factory_one
    assert factory_two.kw["bind"] is engine_two
    assert engine_one not in (factory_two.kw["bind"],)


def test_removing_database_url_discards_cached_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://127.0.0.1/smartkb")
    get_engine()
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(DatabaseNotConfiguredError, match="DATABASE_URL"):
        get_engine()

    assert db._engine is None
    assert db._session_factory is None
    assert db._bound_url is None


def test_check_postgres_executes_select_1(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://127.0.0.1/smartkb")
    executed: list[str] = []

    class Connection:
        def execute(self, statement: object) -> None:
            executed.append(str(statement))

        def __enter__(self) -> Connection:
            return self

        def __exit__(self, *args: object) -> bool:
            return False

    class Engine:
        def connect(self) -> Connection:
            return Connection()

    monkeypatch.setattr(db, "get_engine", lambda: Engine())

    assert check_postgres() == {"configured": True, "connected": True, "status": "ok"}
    assert executed == [str(text("SELECT 1"))]


def test_check_postgres_failure_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://127.0.0.1/smartkb")

    class Engine:
        def connect(self) -> None:
            raise ConnectionError("database is down")

    monkeypatch.setattr(db, "get_engine", lambda: Engine())

    assert check_postgres() == {"configured": True, "connected": False, "status": "unavailable"}


def test_check_postgres_without_url_is_not_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://127.0.0.1/smartkb")
    get_engine()
    monkeypatch.delenv("DATABASE_URL", raising=False)

    assert check_postgres() == {"configured": False, "connected": False, "status": "not_configured"}
    assert db._engine is None


def test_get_db_closes_session(monkeypatch: pytest.MonkeyPatch) -> None:
    closed = {"value": False}

    class FakeSession:
        def close(self) -> None:
            closed["value"] = True

    monkeypatch.setattr(db, "get_session_factory", lambda: lambda: FakeSession())
    generator = get_db()
    session = next(generator)

    assert isinstance(session, FakeSession)
    with pytest.raises(StopIteration):
        next(generator)
    assert closed["value"] is True


def test_get_db_closes_session_when_use_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    closed = {"value": False}

    class FakeSession:
        def close(self) -> None:
            closed["value"] = True

    monkeypatch.setattr(db, "get_session_factory", lambda: lambda: FakeSession())
    generator = get_db()
    next(generator)

    with pytest.raises(RuntimeError, match="boom"):
        generator.throw(RuntimeError("boom"))
    assert closed["value"] is True


def test_get_db_without_database_url_raises_config_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)

    generator = get_db()
    with pytest.raises(DatabaseNotConfiguredError, match="DATABASE_URL is not configured"):
        next(generator)


def test_baseline_revision_creates_no_business_tables() -> None:
    source = Path("alembic/versions/0001_baseline.py").read_text(encoding="utf-8")
    upgrade = source.split("def upgrade", maxsplit=1)[1].split("def downgrade", maxsplit=1)[0]
    assert "create_table" not in upgrade
    assert "pass" in upgrade
