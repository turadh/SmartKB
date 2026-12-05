"""GET /health/ready — readiness. Phase 1 reports unconfigured dependencies."""


def test_ready_without_urls_is_not_configured(client, monkeypatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("REDIS_URL", raising=False)

    response = client.get("/health/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["ready"] is False
    assert body["postgres"]["status"] == "not_configured"
    assert body["redis"]["status"] == "not_configured"
    assert body["postgres"]["connected"] is False
    assert body["redis"]["connected"] is False


def test_ready_when_postgres_probe_fails(client, monkeypatch) -> None:
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setattr(
        "app.main.check_postgres",
        lambda: {"configured": True, "connected": False, "status": "unavailable"},
    )

    response = client.get("/health/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["ready"] is False
    assert body["postgres"]["status"] == "unavailable"
    assert body["postgres"]["connected"] is False
    assert body["redis"]["status"] == "not_configured"


def test_ready_when_postgres_probe_succeeds_but_redis_is_not_configured(client, monkeypatch) -> None:
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setattr(
        "app.main.check_postgres",
        lambda: {"configured": True, "connected": True, "status": "ok"},
    )

    response = client.get("/health/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["ready"] is False
    assert body["postgres"]["status"] == "ok"
    assert body["postgres"]["connected"] is True
    assert body["redis"]["status"] == "not_configured"


def test_ready_when_postgres_and_redis_are_up(client, monkeypatch) -> None:
    monkeypatch.setattr(
        "app.main.check_postgres",
        lambda: {"configured": True, "connected": True, "status": "ok"},
    )
    monkeypatch.setattr(
        "app.main.check_redis",
        lambda: {"configured": True, "connected": True, "status": "ok"},
    )

    response = client.get("/health/ready")

    assert response.status_code == 200
    body = response.json()
    assert body["ready"] is True
    assert body["redis"]["status"] == "ok"
    assert body["postgres"]["status"] == "ok"


def test_check_redis_reports_unavailable_when_the_port_is_closed(monkeypatch) -> None:
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6399/0")
    from app.redis_client import check_redis

    status = check_redis()

    assert status["configured"] is True
    assert status["connected"] is False
    assert status["status"] == "unavailable"
