"""Runs only when PostgreSQL is up and pytest is invoked with -m integration."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app.db import check_postgres, get_engine

pytestmark = pytest.mark.integration

BACKEND_DIR = Path(__file__).resolve().parents[2]


@pytest.fixture
def database_url() -> str:
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        pytest.skip("DATABASE_URL is not set")
    return url


def test_postgres_select_1(database_url: str) -> None:
    del database_url
    status = check_postgres()
    assert status["connected"] is True
    assert status["status"] == "ok"


def test_migration_creates_users_and_alembic_version(database_url: str) -> None:
    del database_url
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    command.upgrade(config, "head")

    with get_engine().connect() as connection:
        tables = connection.execute(
            text(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public'
                """
            )
        ).scalars().all()

    assert "alembic_version" in tables
    assert "users" in tables
    assert "knowledge_bases" in tables
    assert "documents" in tables
    assert "chunks" in tables
    assert "conversations" in tables
    assert "messages" in tables


def test_chunks_embedding_is_pgvector(database_url: str) -> None:
    del database_url
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    command.upgrade(config, "head")

    with get_engine().connect() as connection:
        extension = connection.execute(
            text("SELECT extname FROM pg_extension WHERE extname = 'vector'")
        ).scalar()
        column_type = connection.execute(
            text(
                """
                SELECT format_type(attribute.atttypid, attribute.atttypmod)
                FROM pg_attribute AS attribute
                JOIN pg_class AS relation ON relation.oid = attribute.attrelid
                JOIN pg_namespace AS namespace ON namespace.oid = relation.relnamespace
                WHERE namespace.nspname = 'public'
                  AND relation.relname = 'chunks'
                  AND attribute.attname = 'embedding'
                """
            )
        ).scalar()

    assert extension == "vector"
    assert column_type == "vector(2048)"
