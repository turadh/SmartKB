"""Ingest, search, ask, and delete-consistency tests. Embedding and the LLM are fakes."""

from __future__ import annotations

from sqlalchemy import select

from app.ai import AIError
from app.models.chunk import Chunk
from app.models.knowledge_base import Document
from app.models.user import ROLE_ADMIN, ROLE_AGENT
from app.text_split import split_text
from tests.support import Api, add_user, auth_header


def fake_embed(texts: list[str]) -> list[list[float]]:
    vectors = []
    for text in texts:
        vectors.append(
            [
                float(text.count("退")),
                float(text.count("款")),
                float(min(len(text), 50)),
                1.0,
            ]
        )
    return vectors


def fake_complete(_prompt: str) -> str:
    return "三天内可以退款。"


def fake_stream(_prompt: str):
    yield "三天内"
    yield "可以退款。"


def _patch_ai(monkeypatch) -> None:
    monkeypatch.setattr("app.ai.embed_texts", fake_embed)
    monkeypatch.setattr("app.ai.complete_text", fake_complete)
    monkeypatch.setattr("app.ai.stream_text", fake_stream)


def _library_with_docs(api: Api, monkeypatch) -> tuple[str, int]:
    _patch_ai(monkeypatch)
    token = add_user(api.factory, "admin@example.com", ROLE_ADMIN)
    created = api.client.post("/knowledge-bases", headers=auth_header(token), json={"name": "制度"})
    library_id = created.json()["id"]
    for name, content in (
        ("refund.txt", "退款规则：三天内可退款。"),
        ("hours.txt", "营业时间是九点。"),
    ):
        uploaded = api.client.post(
            f"/knowledge-bases/{library_id}/documents",
            headers=auth_header(token),
            files={"file": (name, content.encode("utf-8"), "text/plain")},
        )
        assert uploaded.status_code == 201
        ingested = api.client.post(f"/documents/{uploaded.json()['id']}/ingest", headers=auth_header(token))
        assert ingested.status_code == 200
        assert ingested.json()["status"] == "ready"
    return token, library_id


def test_split_text_overlaps_long_input() -> None:
    pieces = split_text("退" * 900)

    assert len(pieces) == 3
    assert split_text("   ") == []


def test_ingest_failure_marks_document_failed(api: Api, monkeypatch) -> None:
    def explode(_texts: list[str]) -> list[list[float]]:
        raise AIError("向量接口调用失败")

    monkeypatch.setattr("app.ai.embed_texts", explode)
    token = add_user(api.factory, "admin@example.com", ROLE_ADMIN)
    created = api.client.post("/knowledge-bases", headers=auth_header(token), json={"name": "制度"})
    uploaded = api.client.post(
        f"/knowledge-bases/{created.json()['id']}/documents",
        headers=auth_header(token),
        files={"file": ("refund.txt", "退款规则".encode("utf-8"), "text/plain")},
    )

    failed = api.client.post(f"/documents/{uploaded.json()['id']}/ingest", headers=auth_header(token))

    assert failed.status_code == 502
    assert "向量接口" in failed.json()["detail"]
    session = api.factory()
    document = session.get(Document, uploaded.json()["id"])
    assert document is not None
    assert document.status == "failed"
    assert session.scalars(select(Chunk)).all() == []
    session.close()


def test_ask_returns_mock_answer_and_citation(api: Api, monkeypatch) -> None:
    token, library_id = _library_with_docs(api, monkeypatch)

    response = api.client.post(
        "/ask",
        headers=auth_header(token),
        json={"knowledge_base_id": library_id, "question": "退款需要几天？"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "三天内可以退款。"
    assert body["citations"][0]["filename"] == "refund.txt"
    assert "退款" in body["citations"][0]["text"]


def test_ask_without_ready_documents_does_not_call_the_model(api: Api, monkeypatch) -> None:
    def explode(_texts: list[str]) -> list[list[float]]:
        raise AssertionError("没有资料时不应该请求向量")

    def explode_chat(_prompt: str) -> str:
        raise AssertionError("没有资料时不应该请求大模型")

    monkeypatch.setattr("app.ai.embed_texts", explode)
    monkeypatch.setattr("app.ai.complete_text", explode_chat)
    token = add_user(api.factory, "agent@example.com", ROLE_AGENT)
    admin = add_user(api.factory, "admin@example.com", ROLE_ADMIN)
    created = api.client.post("/knowledge-bases", headers=auth_header(admin), json={"name": "空库"})

    denied = api.client.post("/ask", json={"knowledge_base_id": created.json()["id"], "question": "你好"})
    response = api.client.post(
        "/ask",
        headers=auth_header(token),
        json={"knowledge_base_id": created.json()["id"], "question": "你好"},
    )

    assert denied.status_code == 401
    assert response.status_code == 200
    assert "没有覆盖" in response.json()["answer"]
    assert response.json()["citations"] == []


def test_delete_document_removes_chunks_from_search(api: Api, monkeypatch) -> None:
    token, library_id = _library_with_docs(api, monkeypatch)
    session = api.factory()
    refund = session.scalar(select(Document).where(Document.original_filename == "refund.txt"))
    assert refund is not None
    refund_id = refund.id
    session.close()

    deleted = api.client.delete(f"/documents/{refund_id}", headers=auth_header(token))
    answer = api.client.post(
        "/ask",
        headers=auth_header(token),
        json={"knowledge_base_id": library_id, "question": "退款需要几天？"},
    )

    assert deleted.status_code == 204
    session = api.factory()
    assert session.scalar(select(Chunk).where(Chunk.document_id == refund_id)) is None
    session.close()
    assert answer.status_code == 200
    names = [item["filename"] for item in answer.json()["citations"]]
    assert "refund.txt" not in names


def test_agent_cannot_delete_a_document(api: Api, monkeypatch) -> None:
    token, _library_id = _library_with_docs(api, monkeypatch)
    agent = add_user(api.factory, "agent@example.com", ROLE_AGENT)
    session = api.factory()
    document = session.scalar(select(Document))
    assert document is not None
    document_id = document.id
    session.close()

    response = api.client.delete(f"/documents/{document_id}", headers=auth_header(agent))

    assert response.status_code == 403
    assert token
