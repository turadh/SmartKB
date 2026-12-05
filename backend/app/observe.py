"""Request counts and the latest error lines. Numbers reset when the process restarts.

This is plain ASGI middleware so streaming answers are not buffered.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections import deque

logger = logging.getLogger("smartkb.access")

_requests = 0
_errors = 0
_total_ms = 0
_recent_errors: deque[dict] = deque(maxlen=30)
_llm_calls = 0
_llm_failures = 0
_llm_ms = 0
_llm_tokens = 0


def record_llm(ok: bool, elapsed_ms: int, tokens: int = 0) -> None:
    global _llm_calls, _llm_failures, _llm_ms, _llm_tokens
    _llm_calls += 1
    _llm_ms += max(0, elapsed_ms)
    _llm_tokens += max(0, tokens)
    if not ok:
        _llm_failures += 1


def llm_snapshot() -> dict:
    average = int(_llm_ms / _llm_calls) if _llm_calls else 0
    return {
        "calls": _llm_calls,
        "failures": _llm_failures,
        "average_ms": average,
        "tokens": _llm_tokens,
    }


def snapshot() -> dict:
    average = int(_total_ms / _requests) if _requests else 0
    error_rate = round(_errors / _requests, 4) if _requests else 0
    return {
        "since": "本次进程启动",
        "requests": _requests,
        "errors": _errors,
        "error_rate": error_rate,
        "average_ms": average,
        "recent_errors": list(_recent_errors),
    }


class AccessLogMiddleware:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        global _requests, _errors, _total_ms
        request_id = uuid.uuid4().hex
        started = time.perf_counter()
        status_code = 500

        async def send_wrapper(message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                headers = list(message.get("headers") or [])
                headers.append((b"x-request-id", request_id.encode("ascii")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            _requests += 1
            _errors += 1
            _remember(scope.get("path", ""), 500, request_id, "未处理异常")
            raise
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        _requests += 1
        _total_ms += elapsed_ms
        if status_code >= 500:
            _errors += 1
            _remember(scope.get("path", ""), status_code, request_id, "HTTP 错误")
        logger.info(
            json.dumps(
                {
                    "request_id": request_id,
                    "method": scope.get("method"),
                    "path": scope.get("path"),
                    "status": status_code,
                    "elapsed_ms": elapsed_ms,
                },
                ensure_ascii=False,
            )
        )


def _remember(path: str, status: int, request_id: str, message: str) -> None:
    _recent_errors.appendleft(
        {"request_id": request_id, "path": path, "status": status, "message": message}
    )
