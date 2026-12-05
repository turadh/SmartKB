"""Redis ping for readiness, and the fixed-window counter used for rate limits."""

from __future__ import annotations

import redis

from app.config import get_redis_url

CONNECT_TIMEOUT_SECONDS = 2


class RedisUnavailable(RuntimeError):
    """REDIS_URL is set, but the server did not answer."""


def check_redis() -> dict[str, bool | str]:
    """Probe Redis with PING. An empty REDIS_URL stays not_configured."""
    url = get_redis_url()
    if url is None:
        return {"configured": False, "connected": False, "status": "not_configured"}
    try:
        client = _client(url)
        client.ping()
    except Exception:
        return {"configured": True, "connected": False, "status": "unavailable"}
    return {"configured": True, "connected": True, "status": "ok"}


def increment(key: str, window_seconds: int) -> int:
    """Increase a counter and return the new value. The key expires after the window."""
    url = get_redis_url()
    if url is None:
        raise RedisUnavailable("REDIS_URL is not configured.")
    try:
        client = _client(url)
        count = int(client.incr(key))
        if client.ttl(key) < 0:
            client.expire(key, window_seconds)
    except RedisUnavailable:
        raise
    except Exception as exc:
        raise RedisUnavailable("Redis 暂不可用") from exc
    return count


def cache_get(key: str) -> str | None:
    url = get_redis_url()
    if url is None:
        return None
    try:
        value = _client(url).get(key)
    except Exception:
        return None
    if value is None:
        return None
    return value.decode() if isinstance(value, bytes) else str(value)


def cache_set(key: str, value: str, ttl_seconds: int) -> None:
    url = get_redis_url()
    if url is None:
        return
    try:
        _client(url).set(key, value, ex=max(1, ttl_seconds))
    except Exception:
        return


def cache_delete(key: str) -> None:
    url = get_redis_url()
    if url is None:
        return
    try:
        _client(url).delete(key)
    except Exception:
        return


def cache_eval(script: str, keys: list[str], args: list[str]) -> int | None:
    """Run a short Redis script. Missing Redis returns None so callers can continue."""
    url = get_redis_url()
    if url is None:
        return None
    try:
        value = _client(url).eval(script, len(keys), *keys, *args)
    except Exception:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def cache_incr(key: str) -> None:
    url = get_redis_url()
    if url is None:
        return
    try:
        _client(url).incr(key)
    except Exception:
        return


def _client(url: str) -> redis.Redis:
    return redis.Redis.from_url(
        url,
        socket_connect_timeout=CONNECT_TIMEOUT_SECONDS,
        socket_timeout=CONNECT_TIMEOUT_SECONDS,
    )
