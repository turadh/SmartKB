"""Cancel flags shared by the API process and the Celery worker.

The in-process set covers tests, where Redis is not configured. A running
worker reads the same flag from Redis, because it cannot see this process.
"""

from __future__ import annotations

from app.redis_client import cache_delete, cache_get, cache_set

_cancelled: set[int] = set()


def _key(document_id: int) -> str:
    return f"smartkb:cancel:{document_id}"


def request_cancel(document_id: int) -> None:
    _cancelled.add(document_id)
    cache_set(_key(document_id), "1", 86_400)


def cancelled(document_id: int) -> bool:
    if document_id in _cancelled:
        return True
    return cache_get(_key(document_id)) == "1"


def clear_cancel(document_id: int) -> None:
    _cancelled.discard(document_id)
    cache_delete(_key(document_id))
