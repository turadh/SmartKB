"""Categories, versions, recycle bin, and office text extraction."""

from __future__ import annotations

import io
import zipfile
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape

from sqlalchemy import select

from app.extract import extract_text
from app.models.knowledge_base import Document
from tests.support import Api, add_user, auth_header


def _docx(text: str) -> bytes:
    document = (
        "<?xml version='1.0' encoding='UTF-8' standalone='yes'?>"
        "<w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'>"
        f"<w:body><w:p><w:r><w:t>{escape(text)}</w:t></w:r></w:p></w:body></w:document>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as package:
        package.writestr("word/document.xml", document)
    return buffer.getvalue()


def test_docx_text_is_extracted(tmp_path) -> None:
    path = tmp_path / "note.docx"
    path.write_bytes(_docx("退款需要三个工作日"))
    assert "退款需要三个工作日" in extract_text(path, ".docx")


def test_duplicate_file_can_become_a_new_version(api: Api) -> None:
    admin = add_user(api.factory, "admin@example.com", "admin")
    created = api.client.post("/knowledge-bases", headers=auth_header(admin), json={"name": "制度"})
    library_id = created.json()["id"]
    payload = {"file": ("rule.txt", b"same words", "text/plain")}
    first = api.client.post(f"/knowledge-bases/{library_id}/documents", headers=auth_header(admin), files=payload)
    again = api.client.post(f"/knowledge-bases/{library_id}/documents", headers=auth_header(admin), files=payload)
    versioned = api.client.post(
        f"/knowledge-bases/{library_id}/documents?on_duplicate=version",
        headers=auth_header(admin),
        files=payload,
    )

    assert first.status_code == 201
    assert again.status_code == 409
    assert versioned.status_code == 201
    assert versioned.json()["id"] == first.json()["id"]
    assert versioned.json()["version_number"] == 2
    listed = api.client.get(f"/knowledge-bases/{library_id}/documents", headers=auth_header(admin))
    assert len(listed.json()) == 1


def test_disabled_library_is_hidden_from_agents(api: Api) -> None:
    admin = add_user(api.factory, "admin@example.com", "admin")
    agent = add_user(api.factory, "agent@example.com", "agent")
    created = api.client.post("/knowledge-bases", headers=auth_header(admin), json={"name": "停用库"})
    library_id = created.json()["id"]
    changed = api.client.patch(
        f"/knowledge-bases/{library_id}/enabled",
        headers=auth_header(admin),
        json={"enabled": False},
    )
    agent_list = api.client.get("/knowledge-bases", headers=auth_header(agent))

    assert changed.status_code == 200
    assert changed.json()["enabled"] is False
    assert library_id not in [item["id"] for item in agent_list.json()]


def test_category_and_recycle(api: Api) -> None:
    admin = add_user(api.factory, "admin@example.com", "admin")
    created = api.client.post("/knowledge-bases", headers=auth_header(admin), json={"name": "分类库"})
    library_id = created.json()["id"]
    category = api.client.post(
        f"/knowledge-bases/{library_id}/categories",
        headers=auth_header(admin),
        json={"name": "售后"},
    )
    uploaded = api.client.post(
        f"/knowledge-bases/{library_id}/documents",
        headers=auth_header(admin),
        files={"file": ("guide.txt", "退款说明".encode(), "text/plain")},
    )
    document_id = uploaded.json()["id"]
    meta = api.client.patch(
        f"/documents/{document_id}/meta",
        headers=auth_header(admin),
        json={"category_id": category.json()["id"], "tag_ids": []},
    )
    preview = api.client.get(f"/documents/{document_id}/preview", headers=auth_header(admin))
    removed = api.client.delete(f"/documents/{document_id}", headers=auth_header(admin))
    recycle = api.client.get("/admin/recycle", headers=auth_header(admin))
    restored = api.client.post(f"/documents/{document_id}/restore", headers=auth_header(admin))

    assert category.status_code == 201
    assert meta.json()["category_id"] == category.json()["id"]
    assert "退款说明" in preview.json()["text"]
    assert removed.status_code == 204
    assert document_id in [item["id"] for item in recycle.json()["documents"]]
    assert restored.status_code == 200
    assert restored.json()["status"] == "uploaded"


def test_expired_recycle_is_removed(api: Api) -> None:
    admin = add_user(api.factory, "admin@example.com", "admin")
    created = api.client.post("/knowledge-bases", headers=auth_header(admin), json={"name": "过期库"})
    uploaded = api.client.post(
        f"/knowledge-bases/{created.json()['id']}/documents",
        headers=auth_header(admin),
        files={"file": ("old.txt", b"old", "text/plain")},
    )
    document_id = uploaded.json()["id"]
    api.client.delete(f"/documents/{document_id}", headers=auth_header(admin))
    session = api.factory()
    document = session.get(Document, document_id)
    assert document is not None
    document.deleted_at = datetime.now(timezone.utc) - timedelta(days=40)
    session.commit()
    session.close()

    recycle = api.client.get("/admin/recycle", headers=auth_header(admin))

    assert document_id not in [item["id"] for item in recycle.json()["documents"]]
    session = api.factory()
    assert session.scalar(select(Document).where(Document.id == document_id)) is None
    session.close()
