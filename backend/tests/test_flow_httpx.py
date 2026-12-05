"""One HTTPX walk from an admin through a mocked answer.

httpx 0.28 exposes ASGITransport on the async client.
"""

from __future__ import annotations

import asyncio

import httpx

from app.main import app
from app.models.user import ROLE_ADMIN
from tests.support import Api, add_user, auth_header
from tests.test_rag import fake_complete, fake_embed


def test_httpx_login_upload_and_ask(api: Api, monkeypatch) -> None:
    monkeypatch.setattr("app.ai.embed_texts", fake_embed)
    monkeypatch.setattr("app.ai.complete_text", fake_complete)
    token = add_user(api.factory, "admin@example.com", ROLE_ADMIN)

    async def run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            created = await client.post(
                "/knowledge-bases",
                headers=auth_header(token),
                json={"name": "制度"},
            )
            uploaded = await client.post(
                f"/knowledge-bases/{created.json()['id']}/documents",
                headers=auth_header(token),
                files={"file": ("refund.txt", "退款规则：三天内可退款。".encode("utf-8"), "text/plain")},
            )
            ingested = await client.post(
                f"/documents/{uploaded.json()['id']}/ingest",
                headers=auth_header(token),
            )
            answer = await client.post(
                "/ask",
                headers=auth_header(token),
                json={"knowledge_base_id": created.json()["id"], "question": "退款需要几天？"},
            )

        assert created.status_code == 201
        assert uploaded.status_code == 201
        assert ingested.status_code == 200
        assert answer.status_code == 200
        assert answer.json()["answer"] == "三天内可以退款。"
        assert answer.json()["citations"][0]["filename"] == "refund.txt"

    asyncio.run(run())
