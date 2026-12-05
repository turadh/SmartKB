"""Second and third stage behavior that must stay real: no invented scores or channels."""

from __future__ import annotations

from app.models.platform import SystemSetting
from app.retrieval import retrieve, take_trace
from app.runtime_config import apply_saved_settings
from app.settings_store import put_settings
from tests.support import Api, add_user, auth_header
from tests.test_rag import fake_embed


def _upload(api: Api, token: str, library_id: int, name: str, content: str) -> dict:
    uploaded = api.client.post(
        f"/knowledge-bases/{library_id}/documents",
        headers=auth_header(token),
        files={"file": (name, content.encode("utf-8"), "text/plain")},
    )
    assert uploaded.status_code == 201
    return uploaded.json()


def test_metrics_stay_closed_until_a_token_is_set(api: Api) -> None:
    admin = add_user(api.factory, "admin@example.com", "admin")
    closed = api.client.get("/metrics")
    assert closed.status_code == 404
    saved = api.client.put(
        "/admin/settings",
        headers=auth_header(admin),
        json={"metrics_token": "metrics-secret"},
    )
    assert saved.status_code == 200
    denied = api.client.get("/metrics", headers={"Authorization": "Bearer wrong"})
    assert denied.status_code == 401
    opened = api.client.get("/metrics", headers={"Authorization": "Bearer metrics-secret"})
    assert opened.status_code == 200
    assert "smartkb_requests" in opened.text


def test_backup_drill_checks_the_checksum(api: Api) -> None:
    admin = add_user(api.factory, "admin@example.com", "admin")
    created = api.client.post("/admin/backups", headers=auth_header(admin))
    assert created.status_code == 201
    assert len(created.json()["checksum"]) == 64
    drill = api.client.post(f"/admin/backups/{created.json()['id']}/drill", headers=auth_header(admin))
    assert drill.status_code == 200
    assert drill.json()["checksum_ok"] is True
    assert drill.json()["ok"] is True


def test_announcement_is_a_real_notice(api: Api) -> None:
    admin = add_user(api.factory, "admin@example.com", "admin")
    created = api.client.post(
        "/admin/announcements",
        headers=auth_header(admin),
        json={"title": "停机通知", "body": "今晚维护", "priority": "important"},
    )
    assert created.status_code == 201
    notices = api.client.get("/notifications?category=announcement", headers=auth_header(admin))
    assert notices.status_code == 200
    assert notices.json()["items"][0]["priority"] == "important"


def test_rollback_needs_an_older_index(api: Api, monkeypatch) -> None:
    monkeypatch.setattr("app.ai.embed_texts", fake_embed)
    token = add_user(api.factory, "admin@example.com", "admin")
    library = api.client.post("/knowledge-bases", headers=auth_header(token), json={"name": "回滚库"})
    uploaded = _upload(api, token, library.json()["id"], "a.txt", "退款规则")
    ingested = api.client.post(f"/documents/{uploaded['id']}/ingest", headers=auth_header(token))
    assert ingested.status_code == 200
    rolled = api.client.post(f"/knowledge-bases/{library.json()['id']}/rollback", headers=auth_header(token))
    assert rolled.status_code == 400


def test_mixed_retrieval_records_both_paths(api: Api, monkeypatch) -> None:
    monkeypatch.setattr("app.ai.embed_texts", fake_embed)
    token = add_user(api.factory, "admin@example.com", "admin")
    library = api.client.post("/knowledge-bases", headers=auth_header(token), json={"name": "混合库"})
    uploaded = _upload(api, token, library.json()["id"], "a.txt", "退款规则：三天内可退款。")
    ingested = api.client.post(f"/documents/{uploaded['id']}/ingest", headers=auth_header(token))
    assert ingested.status_code == 200
    session = api.factory()
    apply_saved_settings(session)
    hits = retrieve(session, library.json()["id"], "退款规则")
    session.close()
    assert hits
    trace = take_trace()
    assert trace["method"] == "混合"
    assert trace["vector_count"] >= 1
    assert trace["keyword_count"] >= 1
    assert trace["reranker"] == "未接入"
    assert trace["rewrite"] == "未启用"


def test_incompatible_embedding_is_rejected(api: Api, monkeypatch) -> None:
    monkeypatch.setattr("app.ai.embed_texts", fake_embed)
    token = add_user(api.factory, "admin@example.com", "admin")
    library = api.client.post("/knowledge-bases", headers=auth_header(token), json={"name": "模型库"})
    first = _upload(api, token, library.json()["id"], "a.txt", "退款规则")
    assert api.client.post(f"/documents/{first['id']}/ingest", headers=auth_header(token)).status_code == 200
    session = api.factory()
    row = session.get(SystemSetting, "embedding_fingerprint")
    assert row is not None
    row.value = "other-model:4"
    session.commit()
    session.close()
    second = _upload(api, token, library.json()["id"], "b.txt", "营业时间")
    failed = api.client.post(f"/documents/{second['id']}/ingest", headers=auth_header(token))
    assert failed.status_code == 400
    assert "不能混用" in failed.json()["detail"]


def test_rewrite_uses_the_model_query(api: Api, monkeypatch) -> None:
    monkeypatch.setattr("app.ai.embed_texts", fake_embed)

    def rewrite(prompt: str) -> str:
        assert "检索查询" in prompt
        return "退款规则"

    monkeypatch.setattr("app.ai.complete_text", rewrite)
    token = add_user(api.factory, "admin@example.com", "admin")
    library = api.client.post("/knowledge-bases", headers=auth_header(token), json={"name": "改写库"})
    uploaded = _upload(api, token, library.json()["id"], "a.txt", "退款规则：三天内可退款。")
    assert api.client.post(f"/documents/{uploaded['id']}/ingest", headers=auth_header(token)).status_code == 200
    session = api.factory()
    put_settings(session, {"rewrite_enabled": "1"}, 1)
    session.commit()
    apply_saved_settings(session)
    retrieve(session, library.json()["id"], "怎么退")
    session.close()
    assert take_trace()["rewrite"] == "退款规则"
