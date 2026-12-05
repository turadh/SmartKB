"""System settings stored in PostgreSQL. Missing keys use these defaults."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.platform import SystemSetting

DEFAULTS: dict[str, str] = {
    "system_name": "知答",
    "language": "zh",
    "timezone": "Asia/Shanghai",
    "max_upload_bytes": "",
    "recycle_days": "30",
    "login_fail_threshold": "5",
    "login_lock_minutes": "15",
    "session_minutes": "",
    "ingest_concurrency": "1",
    "top_k": "",
    "chunk_size": "",
    "chunk_overlap": "",
    "similarity_min": "",
    "context_turns": "3",
    "cache_ttl": "120",
    "allowed_suffixes": "",
    "logo_path": "",
    "maintenance": "0",
    "llm_base_url": "",
    "llm_model": "",
    "llm_api_key": "",
    "embedding_model": "",
    "embedding_fingerprint": "",
    "rewrite_enabled": "0",
    "semantic_cache": "0",
    "rerank_base_url": "",
    "rerank_model": "",
    "rerank_api_key": "",
    "price_per_1k": "",
    "webhook_enabled": "0",
    "webhook_url": "",
    "smtp_host": "",
    "smtp_port": "",
    "smtp_user": "",
    "smtp_password": "",
    "smtp_to": "",
    "notice_days": "90",
    "backup_interval_hours": "",
    "alert_cpu": "",
    "alert_disk": "",
    "alert_error_rate": "",
    "metrics_token": "",
    "export_days": "7",
}


def settings_map(db: Session) -> dict[str, str]:
    stored = {row.key: row.value for row in db.scalars(select(SystemSetting))}
    return {**DEFAULTS, **stored}


def setting_int(values: dict[str, str], key: str, fallback: int) -> int:
    raw = values.get(key, "").strip()
    if not raw:
        return fallback
    try:
        number = int(raw)
    except ValueError:
        return fallback
    return number if number > 0 else fallback


def setting_float(values: dict[str, str], key: str) -> float | None:
    raw = values.get(key, "").strip()
    if not raw:
        return None
    try:
        number = float(raw)
    except ValueError:
        return None
    if number <= 0:
        return None
    return number


def put_settings(db: Session, updates: dict[str, str], user_id: int) -> None:
    now = datetime.now(timezone.utc)
    for key, value in updates.items():
        if key not in DEFAULTS:
            continue
        row = db.get(SystemSetting, key)
        if row is None:
            db.add(SystemSetting(key=key, value=value, updated_by=user_id, updated_at=now))
        else:
            row.value = value
            row.updated_by = user_id
            row.updated_at = now
