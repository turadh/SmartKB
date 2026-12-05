"""Runtime settings read from process environment variables.

Empty URLs mean "not configured", which GET /health/ready reports explicitly.
Values are read when called, so tests can set environment variables.
JWT_SECRET is required only when issuing or checking a login token.
"""

from __future__ import annotations

import os
from pathlib import Path

# pgvector column created by Alembic. PostgreSQL installs must keep this size.
# 2048 is the default size of doubao-embedding-vision on Volcengine Ark.
POSTGRES_EMBEDDING_DIMENSIONS = 2048


def _load_dotenv() -> None:
    """Load the repo .env once. Existing process variables stay as they are."""
    path = Path(__file__).resolve().parents[2] / ".env"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


_load_dotenv()


def _optional_url(name: str) -> str | None:
    value = os.getenv(name, "").strip()
    return value or None


def get_database_url() -> str | None:
    return _optional_url("DATABASE_URL")


def get_redis_url() -> str | None:
    return _optional_url("REDIS_URL")


def get_jwt_secret() -> str | None:
    value = os.getenv("JWT_SECRET", "").strip()
    return value or None


def get_jwt_expire_minutes() -> int:
    return _positive_int("JWT_EXPIRE_MINUTES", 60)


def get_upload_dir() -> str | None:
    return _optional_url("UPLOAD_DIR")


def get_max_upload_bytes() -> int:
    return _positive_int("MAX_UPLOAD_BYTES", 1_000_000)


def get_embedding_dimensions() -> int:
    return _positive_int("EMBEDDING_DIMENSIONS", POSTGRES_EMBEDDING_DIMENSIONS)


def get_top_k() -> int:
    return _positive_int("TOP_K", 4)


def get_rate_limit() -> tuple[int, int]:
    return (
        _positive_int("RATE_LIMIT_REQUESTS", 20),
        _positive_int("RATE_LIMIT_WINDOW_SECONDS", 60),
    )


def get_embedding_base_url() -> str | None:
    return _optional_url("EMBEDDING_BASE_URL")


def get_embedding_api_key() -> str | None:
    return _optional_secret("EMBEDDING_API_KEY")


def get_embedding_model() -> str:
    return os.getenv("EMBEDDING_MODEL", "").strip() or "text-embedding-3-small"


def get_llm_base_url() -> str | None:
    return _optional_url("LLM_BASE_URL")


def get_llm_api_key() -> str | None:
    return _optional_secret("LLM_API_KEY")


def get_llm_model() -> str:
    return os.getenv("LLM_MODEL", "").strip() or "gpt-4o-mini"


def _optional_secret(name: str) -> str | None:
    value = os.getenv(name, "").strip()
    return value or None


def _positive_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        number = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be a positive integer.") from exc
    if number <= 0:
        raise RuntimeError(f"{name} must be a positive integer.")
    return number
