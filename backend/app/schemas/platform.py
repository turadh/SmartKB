"""Bodies for the admin platform APIs."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field, field_validator


class UserWrite(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=72)
    role: str
    access_limited: bool = False

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        email = value.strip().lower()
        local, separator, domain = email.partition("@")
        if separator != "@" or not local or not domain or "." not in domain or " " in email:
            raise ValueError("邮箱格式不正确")
        return email


class UserPatch(BaseModel):
    role: str | None = None
    disabled: bool | None = None
    access_limited: bool | None = None


class PasswordReset(BaseModel):
    password: str = Field(min_length=8, max_length=72)


class GrantWrite(BaseModel):
    knowledge_base_id: int
    can_manage: bool = False
    can_download: bool = False


class SettingsWrite(BaseModel):
    system_name: str | None = Field(default=None, max_length=80)
    language: str | None = None
    timezone: str | None = Field(default=None, max_length=64)
    max_upload_bytes: int | None = Field(default=None, ge=1, le=50_000_000)
    recycle_days: int | None = Field(default=None, ge=1, le=3650)
    login_fail_threshold: int | None = Field(default=None, ge=1, le=20)
    login_lock_minutes: int | None = Field(default=None, ge=1, le=1440)
    session_minutes: int | None = Field(default=None, ge=5, le=10080)
    ingest_concurrency: int | None = Field(default=None, ge=1, le=32)
    top_k: int | None = Field(default=None, ge=1, le=20)
    chunk_size: int | None = Field(default=None, ge=100, le=4000)
    chunk_overlap: int | None = Field(default=None, ge=0, le=1000)
    similarity_min: str | None = Field(default=None, max_length=16)
    context_turns: int | None = Field(default=None, ge=0, le=20)
    cache_ttl: int | None = Field(default=None, ge=0, le=86400)
    allowed_suffixes: str | None = Field(default=None, max_length=200)
    maintenance: bool | None = None
    llm_base_url: str | None = Field(default=None, max_length=300)
    llm_model: str | None = Field(default=None, max_length=120)
    llm_api_key: str | None = Field(default=None, max_length=300)
    embedding_model: str | None = Field(default=None, max_length=120)
    rewrite_enabled: bool | None = None
    semantic_cache: bool | None = None
    rerank_base_url: str | None = Field(default=None, max_length=300)
    rerank_model: str | None = Field(default=None, max_length=120)
    rerank_api_key: str | None = Field(default=None, max_length=300)
    price_per_1k: str | None = Field(default=None, max_length=16)
    webhook_enabled: bool | None = None
    webhook_url: str | None = Field(default=None, max_length=300)
    smtp_host: str | None = Field(default=None, max_length=200)
    smtp_port: int | None = Field(default=None, ge=1, le=65535)
    smtp_user: str | None = Field(default=None, max_length=200)
    smtp_password: str | None = Field(default=None, max_length=300)
    smtp_to: str | None = Field(default=None, max_length=200)
    notice_days: int | None = Field(default=None, ge=1, le=3650)
    backup_interval_hours: int | None = Field(default=None, ge=0, le=8760)
    alert_cpu: str | None = Field(default=None, max_length=16)
    alert_disk: str | None = Field(default=None, max_length=16)
    alert_error_rate: str | None = Field(default=None, max_length=16)
    metrics_token: str | None = Field(default=None, max_length=120)
    export_days: int | None = Field(default=None, ge=1, le=365)


class AnnounceWrite(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=2000)
    priority: str = Field(default="normal", pattern="^(normal|important|urgent)$")


class QaPatch(BaseModel):
    status: str = Field(pattern="^(pending|doing|done)$")
    note: str | None = Field(default=None, max_length=2000)
    document_hint: str | None = Field(default=None, max_length=255)


class RestoreWrite(BaseModel):
    confirm: str
