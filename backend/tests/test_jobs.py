"""Celery hand-off stays out of the request when tests are not in sync mode."""

from __future__ import annotations

from app.job_state import cancelled, clear_cancel, request_cancel
from tests.support import Api, add_user, auth_header


def test_cancel_flag_reaches_redis(monkeypatch) -> None:
    store: dict[str, str] = {}
    monkeypatch.setattr("app.job_state.cache_set", lambda key, value, _ttl: store.__setitem__(key, value))
    monkeypatch.setattr("app.job_state.cache_get", lambda key: store.get(key))
    monkeypatch.setattr("app.job_state.cache_delete", lambda key: store.pop(key, None))

    clear_cancel(41)
    request_cancel(41)
    import app.job_state as job_state

    job_state._cancelled.discard(41)
    assert cancelled(41)
    clear_cancel(41)
    assert not cancelled(41)


def test_enqueue_sends_the_job_to_celery(api: Api, monkeypatch) -> None:
    monkeypatch.setenv("SMARTKB_SYNC_JOBS", "0")
    sent: list[int] = []
    monkeypatch.setattr("app.celery_app.index_document.delay", lambda job_id: sent.append(job_id))
    token = add_user(api.factory, "admin@example.com", "admin")
    created = api.client.post("/knowledge-bases", headers=auth_header(token), json={"name": "队列库"})
    uploaded = api.client.post(
        f"/knowledge-bases/{created.json()['id']}/documents",
        headers=auth_header(token),
        files={"file": ("note.txt", "你好".encode("utf-8"), "text/plain")},
    )

    queued = api.client.post(f"/documents/{uploaded.json()['id']}/ingest", headers=auth_header(token))

    assert queued.status_code == 200
    assert queued.json()["status"] == "queued"
    assert len(sent) == 1


def test_enqueue_marks_failure_when_celery_rejects(api: Api, monkeypatch) -> None:
    monkeypatch.setenv("SMARTKB_SYNC_JOBS", "0")

    def refuse(_job_id: int) -> None:
        raise ConnectionError("broker down")

    monkeypatch.setattr("app.celery_app.index_document.delay", refuse)
    token = add_user(api.factory, "admin@example.com", "admin")
    created = api.client.post("/knowledge-bases", headers=auth_header(token), json={"name": "失败库"})
    uploaded = api.client.post(
        f"/knowledge-bases/{created.json()['id']}/documents",
        headers=auth_header(token),
        files={"file": ("note.txt", "你好".encode("utf-8"), "text/plain")},
    )

    failed = api.client.post(f"/documents/{uploaded.json()['id']}/ingest", headers=auth_header(token))

    assert failed.status_code == 400
    assert "Celery" in failed.json()["detail"]


def test_tasks_stay_disconnected_without_a_worker(api: Api) -> None:
    token = add_user(api.factory, "admin@example.com", "admin")
    body = api.client.get("/admin/tasks", headers=auth_header(token)).json()
    assert body["celery"] == "未接入"
    assert "run_worker.py" in body["note"]


def test_tasks_show_connected_when_the_worker_heartbeats(api: Api, monkeypatch) -> None:
    monkeypatch.setattr("app.celery_app.worker_connected", lambda: True)
    token = add_user(api.factory, "admin@example.com", "admin")
    body = api.client.get("/admin/tasks", headers=auth_header(token)).json()
    assert body["celery"] == "已连接"
    assert "Celery Worker" in body["note"]
