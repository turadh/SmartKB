"""GET /health — liveness. Must succeed without Postgres or Redis."""


def test_health_returns_ok(client) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
