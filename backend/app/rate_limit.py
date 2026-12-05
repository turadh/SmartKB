"""Limit how often one user can ask or send a chat message.

Redis is used when REDIS_URL is set, so several API processes share one counter.
Without Redis, the limit is kept in this process. A Redis outage rejects the
request instead of turning the limit off.
"""

from __future__ import annotations

import time

from fastapi import Depends, HTTPException

from app.config import get_rate_limit, get_redis_url
from app.models.user import User
from app.redis_client import RedisUnavailable, increment
from app.routers.auth import get_current_user

_hits: dict[int, list[float]] = {}


def reset_rate_limits() -> None:
    """Clear the in-process counters. Tests call this between cases."""
    _hits.clear()


def enforce_rate_limit(user: User = Depends(get_current_user)) -> User:
    """401 stays with get_current_user. Too many calls become 429."""
    limit, window = get_rate_limit()
    try:
        allowed = _allow(user.id, limit, window)
    except RedisUnavailable as exc:
        raise HTTPException(status_code=503, detail="Redis 暂不可用，已拒绝请求") from exc
    if not allowed:
        raise HTTPException(status_code=429, detail="请求过于频繁，请稍后再试")
    return user


def _allow(user_id: int, limit: int, window: int) -> bool:
    if get_redis_url() is not None:
        count = increment(f"smartkb:rate:{user_id}", window)
        return count <= limit
    now = time.monotonic()
    recent = [stamp for stamp in _hits.get(user_id, []) if stamp > now - window]
    if len(recent) >= limit:
        _hits[user_id] = recent
        return False
    recent.append(now)
    _hits[user_id] = recent
    return True
