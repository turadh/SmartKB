"""Chat history, SSE, and rate limit tests."""

from __future__ import annotations

import json

from sqlalchemy import select

from app.models.conversation import Message
from app.models.user import ROLE_ADMIN, ROLE_AGENT
from app.rate_limit import reset_rate_limits
from app.redis_client import RedisUnavailable
from tests.support import Api, add_user, auth_header
from tests.test_rag import _library_with_docs, _patch_ai


def test_chat_stream_saves_history(api: Api, monkeypatch) -> None:
    token, library_id = _library_with_docs(api, monkeypatch)
    created = api.client.post(
        "/conversations",
        headers=auth_header(token),
        json={"knowledge_base_id": library_id},
    )
    assert created.status_code == 201
    conversation_id = created.json()["id"]

    response = api.client.post(
        f"/conversations/{conversation_id}/messages",
        headers=auth_header(token),
        json={"content": "退款需要几天？"},
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "三天内" in response.text
    assert "可以退款。" in response.text
    session = api.factory()
    messages = list(session.scalars(select(Message).order_by(Message.id)))
    assert [item.role for item in messages] == ["user", "assistant"]
    assert messages[1].content == "三天内可以退款。"
    assert messages[1].citations[0]["filename"] == "refund.txt"
    session.close()

    other = add_user(api.factory, "other@example.com", ROLE_AGENT)
    hidden = api.client.get(f"/conversations/{conversation_id}", headers=auth_header(other))
    assert hidden.status_code == 404


def test_regenerate_replaces_the_last_answer(api: Api, monkeypatch) -> None:
    token, library_id = _library_with_docs(api, monkeypatch)
    created = api.client.post(
        "/conversations",
        headers=auth_header(token),
        json={"knowledge_base_id": library_id},
    )
    conversation_id = created.json()["id"]
    api.client.post(
        f"/conversations/{conversation_id}/messages",
        headers=auth_header(token),
        json={"content": "退款需要几天？"},
    )

    again = api.client.post(
        f"/conversations/{conversation_id}/regenerate",
        headers=auth_header(token),
    )

    assert again.status_code == 200
    assert "message_id" in again.text
    session = api.factory()
    messages = list(session.scalars(select(Message).order_by(Message.id)))
    session.close()
    assert [item.role for item in messages] == ["user", "assistant"]
    assert messages[1].content == "三天内可以退款。"


def test_feedback_is_saved_for_the_owner(api: Api, monkeypatch) -> None:
    token, library_id = _library_with_docs(api, monkeypatch)
    created = api.client.post(
        "/conversations",
        headers=auth_header(token),
        json={"knowledge_base_id": library_id},
    )
    conversation_id = created.json()["id"]
    streamed = api.client.post(
        f"/conversations/{conversation_id}/messages",
        headers=auth_header(token),
        json={"content": "退款需要几天？"},
    )
    message_id = _message_id(streamed.text)
    saved = api.client.post(
        f"/messages/{message_id}/feedback",
        headers=auth_header(token),
        json={"vote": "up"},
    )
    changed = api.client.post(
        f"/messages/{message_id}/feedback",
        headers=auth_header(token),
        json={"vote": "down"},
    )
    detail = api.client.get(f"/conversations/{conversation_id}", headers=auth_header(token))
    other = add_user(api.factory, "other@example.com", ROLE_AGENT)
    hidden = api.client.post(
        f"/messages/{message_id}/feedback",
        headers=auth_header(other),
        json={"vote": "up"},
    )

    assert saved.status_code == 200
    assert changed.json()["vote"] == "down"
    assistant = detail.json()["messages"][1]
    assert assistant["vote"] == "down"
    assert hidden.status_code == 404


def _message_id(body: str) -> int:
    for line in body.splitlines():
        if line.startswith("data:"):
            payload = json.loads(line.removeprefix("data:").strip())
            if payload.get("message_id"):
                return int(payload["message_id"])
    raise AssertionError("SSE did not include message_id")


def test_chat_without_documents_does_not_stream_from_the_model(api: Api, monkeypatch) -> None:
    def explode(_prompt: str):
        raise AssertionError("没有资料时不应该请求大模型")
        yield ""

    monkeypatch.setattr("app.ai.stream_text", explode)
    monkeypatch.setattr("app.ai.embed_texts", lambda _texts: (_ for _ in ()).throw(AssertionError("no embed")))
    token = add_user(api.factory, "agent@example.com", ROLE_AGENT)
    admin = add_user(api.factory, "admin@example.com", ROLE_ADMIN)
    library = api.client.post("/knowledge-bases", headers=auth_header(admin), json={"name": "空库"})
    created = api.client.post(
        "/conversations",
        headers=auth_header(token),
        json={"knowledge_base_id": library.json()["id"]},
    )

    response = api.client.post(
        f"/conversations/{created.json()['id']}/messages",
        headers=auth_header(token),
        json={"content": "你好"},
    )

    assert response.status_code == 200
    assert "没有覆盖" in response.text


def test_rate_limit_returns_429(api: Api, monkeypatch) -> None:
    _patch_ai(monkeypatch)
    monkeypatch.setenv("RATE_LIMIT_REQUESTS", "1")
    reset_rate_limits()
    token = add_user(api.factory, "agent@example.com", ROLE_AGENT)
    admin = add_user(api.factory, "admin@example.com", ROLE_ADMIN)
    library = api.client.post("/knowledge-bases", headers=auth_header(admin), json={"name": "空库"})
    created = api.client.post(
        "/conversations",
        headers=auth_header(token),
        json={"knowledge_base_id": library.json()["id"]},
    )
    first = api.client.post(
        f"/conversations/{created.json()['id']}/messages",
        headers=auth_header(token),
        json={"content": "你好"},
    )
    second = api.client.post(
        f"/conversations/{created.json()['id']}/messages",
        headers=auth_header(token),
        json={"content": "再问一次"},
    )

    assert first.status_code == 200
    assert second.status_code == 429


def test_redis_rate_limit_fails_closed(api: Api, monkeypatch) -> None:
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    monkeypatch.setattr(
        "app.rate_limit.increment",
        lambda _key, _window: (_ for _ in ()).throw(RedisUnavailable("down")),
    )
    token = add_user(api.factory, "agent@example.com", ROLE_AGENT)
    admin = add_user(api.factory, "admin@example.com", ROLE_ADMIN)
    library = api.client.post("/knowledge-bases", headers=auth_header(admin), json={"name": "空库"})
    created = api.client.post(
        "/conversations",
        headers=auth_header(token),
        json={"knowledge_base_id": library.json()["id"]},
    )

    response = api.client.post(
        f"/conversations/{created.json()['id']}/messages",
        headers=auth_header(token),
        json={"content": "你好"},
    )

    assert response.status_code == 503
    assert "Redis" in response.json()["detail"]
