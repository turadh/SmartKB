"""Saved model settings for the current request. Empty values keep the environment."""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.secrets import decrypt_secret
from app.settings_store import setting_float, setting_int, settings_map

_choice: ContextVar["ModelChoice | None"] = ContextVar("model_choice", default=None)


@dataclass
class ModelChoice:
    base_url: str | None = None
    api_key: str | None = None
    model: str | None = None
    embedding_model: str | None = None
    top_k: int | None = None
    similarity_min: float | None = None
    context_turns: int = 3
    cache_ttl: int = 120
    rewrite_enabled: bool = False
    semantic_cache: bool = False
    rerank_base_url: str | None = None
    rerank_model: str | None = None
    rerank_api_key: str | None = None


def apply_saved_settings(db: Session) -> None:
    values = settings_map(db)
    choice = ModelChoice(
        base_url=values["llm_base_url"].strip() or None,
        api_key=decrypt_secret(values["llm_api_key"]),
        model=values["llm_model"].strip() or None,
        embedding_model=values["embedding_model"].strip() or None,
        top_k=setting_int(values, "top_k", 0) or None,
        similarity_min=setting_float(values, "similarity_min"),
        context_turns=setting_int(values, "context_turns", 3),
        cache_ttl=setting_int(values, "cache_ttl", 120),
        rewrite_enabled=values.get("rewrite_enabled", "0") == "1",
        semantic_cache=values.get("semantic_cache", "0") == "1",
        rerank_base_url=values.get("rerank_base_url", "").strip() or None,
        rerank_model=values.get("rerank_model", "").strip() or None,
        rerank_api_key=decrypt_secret(values.get("rerank_api_key", "")),
    )
    _choice.set(choice)


def current_choice() -> ModelChoice | None:
    return _choice.get()
