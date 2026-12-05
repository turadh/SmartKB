"""Knowledge base models, admin dependency, and admin bootstrap. SQLite only."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.db as db
from app.bootstrap_admin import AdminBootstrapError, create_admin, main
from app.db import Base, get_db
from app.deps import get_current_admin
from app.models.knowledge_base import Document, KnowledgeBase
from app.models.user import ROLE_ADMIN, ROLE_AGENT, User
from app.security import create_access_token, hash_password

PASSWORD = "password12"


def _sqlite_engine():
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

    return engine


@pytest.fixture
def session() -> Iterator[Session]:
    engine = _sqlite_engine()
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    db_session = factory()
    try:
        yield db_session
    finally:
        db_session.close()
        engine.dispose()


def _user(role: str, email: str) -> User:
    return User(email=email, password_hash=hash_password(PASSWORD), role=role)


def test_knowledge_base_can_be_created(session: Session) -> None:
    owner = _user(ROLE_AGENT, "owner@example.com")
    session.add(owner)
    session.commit()

    library = KnowledgeBase(name="产品手册", description=None, created_by=owner.id)
    session.add(library)
    session.commit()

    assert library.id is not None
    assert library.description is None
    assert library.created_at is not None
    assert library.updated_at is not None


def test_document_belongs_to_knowledge_base(session: Session) -> None:
    owner = _user(ROLE_AGENT, "owner@example.com")
    session.add(owner)
    session.commit()
    library = KnowledgeBase(name="产品手册", created_by=owner.id)
    session.add(library)
    session.commit()

    document = Document(
        knowledge_base_id=library.id,
        original_filename="guide.txt",
        stored_path="kb_1/guide.txt",
        size_bytes=12,
        created_by=owner.id,
    )
    session.add(document)
    session.commit()
    session.refresh(document)

    assert document.status == "uploaded"
    assert document.knowledge_base.id == library.id
    assert library.documents[0].id == document.id


def test_knowledge_base_name_is_unique(session: Session) -> None:
    owner = _user(ROLE_AGENT, "owner@example.com")
    session.add(owner)
    session.commit()
    session.add(KnowledgeBase(name="产品手册", created_by=owner.id))
    session.commit()
    session.add(KnowledgeBase(name="产品手册", created_by=owner.id))

    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_document_foreign_key_rejects_missing_knowledge_base(session: Session) -> None:
    owner = _user(ROLE_AGENT, "owner@example.com")
    session.add(owner)
    session.commit()
    session.add(
        Document(
            knowledge_base_id=999,
            original_filename="guide.txt",
            stored_path="missing.txt",
            size_bytes=1,
            created_by=owner.id,
        )
    )

    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_deleting_knowledge_base_cascades_documents(session: Session) -> None:
    owner = _user(ROLE_AGENT, "owner@example.com")
    session.add(owner)
    session.commit()
    library = KnowledgeBase(name="产品手册", created_by=owner.id)
    session.add(library)
    session.commit()
    session.add(
        Document(
            knowledge_base_id=library.id,
            original_filename="guide.txt",
            stored_path="kb/guide.txt",
            size_bytes=4,
            created_by=owner.id,
        )
    )
    session.commit()

    session.delete(library)
    session.commit()

    assert session.scalars(select(Document)).all() == []


admin_app = FastAPI()


@admin_app.get("/admin-check")
def admin_check(user: User = Depends(get_current_admin)) -> dict[str, str]:
    return {"role": user.role}


@pytest.fixture
def admin_client(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[TestClient, sessionmaker[Session]]]:
    monkeypatch.setenv("JWT_SECRET", "test-secret-key-at-least-32-bytes")
    engine = _sqlite_engine()
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_get_db() -> Iterator[Session]:
        db_session = factory()
        try:
            yield db_session
        finally:
            db_session.close()

    admin_app.dependency_overrides[get_db] = override_get_db
    with TestClient(admin_app) as client:
        yield client, factory
    admin_app.dependency_overrides.clear()
    engine.dispose()


def _token_for(user: User) -> str:
    return create_access_token(user.id, user.role)


def test_admin_dependency_allows_admin(admin_client: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, factory = admin_client
    db_session = factory()
    admin = _user(ROLE_ADMIN, "admin@example.com")
    db_session.add(admin)
    db_session.commit()
    token = _token_for(admin)
    db_session.close()

    response = client.get("/admin-check", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json()["role"] == ROLE_ADMIN


def test_admin_dependency_rejects_agent(admin_client: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, factory = admin_client
    db_session = factory()
    agent = _user(ROLE_AGENT, "agent@example.com")
    db_session.add(agent)
    db_session.commit()
    token = _token_for(agent)
    db_session.close()

    response = client.get("/admin-check", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 403
    assert response.json()["detail"] == "需要管理员权限"


def test_admin_dependency_without_token_is_unauthorized(
    admin_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _factory = admin_client

    response = client.get("/admin-check")

    assert response.status_code == 401


@pytest.fixture
def bootstrap_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[sessionmaker[Session]]:
    database_file = tmp_path / "bootstrap.sqlite"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database_file.as_posix()}")
    monkeypatch.delenv("ADMIN_EMAIL", raising=False)
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    db._drop_cache()
    engine = db.get_engine()

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_connection, _record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    factory = db.get_session_factory()
    try:
        yield factory
    finally:
        db._drop_cache()


def test_bootstrap_refuses_when_email_is_taken(
    bootstrap_database: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_session = bootstrap_database()
    db_session.add(_user(ROLE_AGENT, "taken@example.com"))
    db_session.commit()
    db_session.close()
    monkeypatch.setenv("ADMIN_EMAIL", "taken@example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", PASSWORD)

    with pytest.raises(AdminBootstrapError, match="already registered"):
        create_admin()

    db_session = bootstrap_database()
    user = db_session.scalar(select(User).where(User.email == "taken@example.com"))
    assert user is not None
    assert user.role == ROLE_AGENT
    assert db_session.scalar(select(User).where(User.role == ROLE_ADMIN)) is None
    db_session.close()


def test_bootstrap_refuses_when_an_admin_already_exists(
    bootstrap_database: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_session = bootstrap_database()
    db_session.add(_user(ROLE_ADMIN, "admin@example.com"))
    db_session.add(_user(ROLE_AGENT, "agent@example.com"))
    db_session.commit()
    db_session.close()
    monkeypatch.setenv("ADMIN_EMAIL", "new-admin@example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", PASSWORD)

    with pytest.raises(AdminBootstrapError, match="already exists"):
        create_admin()

    db_session = bootstrap_database()
    assert db_session.scalar(select(User).where(User.email == "new-admin@example.com")) is None
    agent = db_session.scalar(select(User).where(User.email == "agent@example.com"))
    assert agent is not None
    assert agent.role == ROLE_AGENT
    db_session.close()


def test_bootstrap_does_not_promote_an_existing_agent(
    bootstrap_database: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_session = bootstrap_database()
    db_session.add(_user(ROLE_AGENT, "agent@example.com"))
    db_session.commit()
    db_session.close()
    monkeypatch.setenv("ADMIN_EMAIL", "Agent@Example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", "another-password")

    with pytest.raises(AdminBootstrapError, match="already registered"):
        create_admin()

    db_session = bootstrap_database()
    user = db_session.scalar(select(User).where(User.email == "agent@example.com"))
    assert user is not None
    assert user.role == ROLE_AGENT
    db_session.close()


def test_bootstrap_creates_admin_without_printing_the_password(
    bootstrap_database: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    del bootstrap_database
    monkeypatch.setenv("ADMIN_EMAIL", "admin@example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", PASSWORD)

    main()

    captured = capsys.readouterr()
    assert PASSWORD not in captured.out
    assert PASSWORD not in captured.err
    assert "admin@example.com" in captured.out
    factory = db.get_session_factory()
    db_session = factory()
    user = db_session.scalar(select(User).where(User.email == "admin@example.com"))
    assert user is not None
    assert user.role == ROLE_ADMIN
    assert user.password_hash != PASSWORD
    assert user.password_hash.startswith("$2")
    db_session.close()


def test_migration_creates_knowledge_tables_without_chunks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    database_file = tmp_path / "migrate.sqlite"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database_file.as_posix()}")
    db._drop_cache()
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    try:
        command.upgrade(config, "0003_knowledge")
        engine = db.get_engine()
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        unique_names = {item["name"] for item in inspector.get_unique_constraints("knowledge_bases")}
        document_fks = inspector.get_foreign_keys("documents")
    finally:
        db._drop_cache()

    assert "knowledge_bases" in tables
    assert "documents" in tables
    assert "chunks" not in tables
    assert "uq_knowledge_bases_name" in unique_names
    cascade = [
        item for item in document_fks if item["referred_table"] == "knowledge_bases"
    ]
    assert cascade
    assert cascade[0]["options"].get("ondelete") == "CASCADE"


def test_head_migration_creates_chunks_and_conversations(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    database_file = tmp_path / "head.sqlite"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database_file.as_posix()}")
    db._drop_cache()
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    try:
        command.upgrade(config, "head")
        engine = db.get_engine()
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
    finally:
        db._drop_cache()

    assert "chunks" in tables
    assert "conversations" in tables
    assert "messages" in tables
    assert "message_feedback" in tables
    assert "audit_logs" in tables
    assert "knowledge_grants" in tables
    assert "system_settings" in tables
    assert "notifications" in tables
    assert "qa_reviews" in tables
    assert "backups" in tables
    assert "categories" in tables
    assert "tags" in tables
    assert "document_tags" in tables
    assert "document_versions" in tables
    assert "index_jobs" in tables
    assert "retrieval_traces" in tables
    assert "alerts" in tables
    assert "export_records" in tables
    assert "delivery_logs" in tables
