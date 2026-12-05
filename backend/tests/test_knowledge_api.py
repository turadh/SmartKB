"""Knowledge base and document API tests. SQLite only, no cloud calls."""

from __future__ import annotations

from sqlalchemy import select

from app.models.knowledge_base import Document, KnowledgeBase
from app.models.user import ROLE_ADMIN, ROLE_AGENT
from tests.support import Api, add_user, auth_header


def _admin(api: Api) -> str:
    return add_user(api.factory, "admin@example.com", ROLE_ADMIN)


def _agent(api: Api) -> str:
    return add_user(api.factory, "agent@example.com", ROLE_AGENT)


def test_create_requires_login(api: Api) -> None:
    response = api.client.post("/knowledge-bases", json={"name": "产品手册"})

    assert response.status_code == 401


def test_agent_cannot_create_or_delete(api: Api) -> None:
    admin = _admin(api)
    agent = _agent(api)
    created = api.client.post(
        "/knowledge-bases",
        headers=auth_header(admin),
        json={"name": "产品手册", "description": "对外说明"},
    )
    assert created.status_code == 201
    library_id = created.json()["id"]

    denied = api.client.post(
        "/knowledge-bases",
        headers=auth_header(agent),
        json={"name": "另一本"},
    )
    listed = api.client.get("/knowledge-bases", headers=auth_header(agent))
    deleted = api.client.delete(f"/knowledge-bases/{library_id}", headers=auth_header(agent))

    assert denied.status_code == 403
    assert denied.json()["detail"] == "需要管理员权限"
    assert listed.status_code == 200
    assert listed.json()[0]["name"] == "产品手册"
    assert "stored_path" not in listed.json()[0]
    assert deleted.status_code == 403


def test_duplicate_name_is_conflict(api: Api) -> None:
    admin = _admin(api)
    first = api.client.post("/knowledge-bases", headers=auth_header(admin), json={"name": "产品手册"})
    second = api.client.post("/knowledge-bases", headers=auth_header(admin), json={"name": "产品手册"})

    assert first.status_code == 201
    assert second.status_code == 409


def test_upload_txt_and_reject_other_files(api: Api) -> None:
    admin = _admin(api)
    created = api.client.post("/knowledge-bases", headers=auth_header(admin), json={"name": "产品手册"})
    library_id = created.json()["id"]
    uploaded = api.client.post(
        f"/knowledge-bases/{library_id}/documents",
        headers=auth_header(admin),
        files={"file": ("../../outside.txt", b"hello", "text/plain")},
    )
    rejected = api.client.post(
        f"/knowledge-bases/{library_id}/documents",
        headers=auth_header(admin),
        files={"file": ("run.exe", b"MZ", "application/octet-stream")},
    )
    empty = api.client.post(
        f"/knowledge-bases/{library_id}/documents",
        headers=auth_header(admin),
        files={"file": ("empty.txt", b"", "text/plain")},
    )

    assert uploaded.status_code == 201
    body = uploaded.json()
    assert body["original_filename"] == "outside.txt"
    assert body["status"] == "uploaded"
    assert "stored_path" not in body
    assert rejected.status_code == 400
    assert empty.status_code == 400

    session = api.factory()
    document = session.scalar(select(Document))
    assert document is not None
    stored = api.upload_dir / document.stored_path
    assert stored.is_file()
    assert stored.read_bytes() == b"hello"
    assert ".." not in document.stored_path
    assert not (api.upload_dir.parent / "outside.txt").exists()
    session.close()


def test_delete_knowledge_base_removes_the_file(api: Api) -> None:
    admin = _admin(api)
    created = api.client.post("/knowledge-bases", headers=auth_header(admin), json={"name": "产品手册"})
    library_id = created.json()["id"]
    api.client.post(
        f"/knowledge-bases/{library_id}/documents",
        headers=auth_header(admin),
        files={"file": ("guide.md", b"# hi", "text/markdown")},
    )
    session = api.factory()
    document = session.scalar(select(Document))
    assert document is not None
    stored = api.upload_dir / document.stored_path
    session.close()

    response = api.client.delete(f"/knowledge-bases/{library_id}", headers=auth_header(admin))

    assert response.status_code == 204
    assert stored.exists()
    session = api.factory()
    library = session.get(KnowledgeBase, library_id)
    assert library is not None
    assert library.deleted_at is not None
    session.close()
    permanent = api.client.delete(f"/knowledge-bases/{library_id}/permanent", headers=auth_header(admin))
    assert permanent.status_code == 204
    assert not stored.exists()
    session = api.factory()
    assert session.get(KnowledgeBase, library_id) is None
    session.close()


def test_upload_over_the_size_limit(api: Api, monkeypatch) -> None:
    monkeypatch.setenv("MAX_UPLOAD_BYTES", "4")
    admin = _admin(api)
    created = api.client.post("/knowledge-bases", headers=auth_header(admin), json={"name": "产品手册"})
    response = api.client.post(
        f"/knowledge-bases/{created.json()['id']}/documents",
        headers=auth_header(admin),
        files={"file": ("guide.txt", b"12345", "text/plain")},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "文件超过大小限制"
