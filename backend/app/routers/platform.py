"""Users, settings, audit, notices, QA reviews, monitor, export, and file backup."""

from __future__ import annotations

import csv
import io
import shutil
import subprocess
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit import notify, record
from app.config import get_database_url, get_llm_api_key, get_llm_base_url, get_llm_model, get_max_upload_bytes
from app.db import check_postgres, get_db
from app.deps import get_current_admin
from app.models.conversation import Conversation, Message, MessageFeedback
from app.models.knowledge_base import Document, KnowledgeBase
from app.models.platform import Alert, AuditLog, BackupRecord, ExportRecord, KnowledgeGrant, Notification, QaReview
from app.models.user import ROLES, User
from app.observe import llm_snapshot, snapshot
from app.redis_client import check_redis
from app.routers.auth import get_current_user
from app.schemas.platform import (
    AnnounceWrite,
    GrantWrite,
    PasswordReset,
    QaPatch,
    RestoreWrite,
    SettingsWrite,
    UserPatch,
    UserWrite,
)
from app.secrets import encrypt_secret, last4, decrypt_secret
from app.security import hash_password, password_is_strong
from app.settings_store import DEFAULTS, put_settings, setting_float, setting_int, settings_map
from app.storage import upload_root

router = APIRouter(tags=["platform"])

_SETTING_FIELDS = (
    "system_name",
    "language",
    "timezone",
    "max_upload_bytes",
    "recycle_days",
    "login_fail_threshold",
    "login_lock_minutes",
    "session_minutes",
    "ingest_concurrency",
    "top_k",
    "chunk_size",
    "chunk_overlap",
    "similarity_min",
    "context_turns",
    "cache_ttl",
    "allowed_suffixes",
    "logo_path",
    "maintenance",
    "llm_base_url",
    "llm_model",
    "embedding_model",
    "rewrite_enabled",
    "semantic_cache",
    "rerank_base_url",
    "rerank_model",
    "price_per_1k",
    "webhook_enabled",
    "webhook_url",
    "smtp_host",
    "smtp_port",
    "smtp_user",
    "smtp_to",
    "notice_days",
    "backup_interval_hours",
    "alert_cpu",
    "alert_disk",
    "alert_error_rate",
    "export_days",
)


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


@router.get("/admin/overview")
def overview(db: Session = Depends(get_db), _user: User = Depends(get_current_admin)) -> dict:
    now = datetime.now(timezone.utc)
    start = (now - timedelta(days=6)).date()
    answers = db.scalar(select(func.count()).select_from(Message).where(Message.role == "assistant")) or 0
    trend = []
    for offset in range(7):
        day = start + timedelta(days=offset)
        day_start = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
        day_end = day_start + timedelta(days=1)
        count = db.scalar(
            select(func.count())
            .select_from(Message)
            .where(Message.role == "assistant", Message.created_at >= day_start, Message.created_at < day_end)
        ) or 0
        trend.append({"label": day.strftime("%m-%d"), "value": count})
    hot_rows = db.execute(
        select(Message.content, func.count())
        .where(Message.role == "user")
        .group_by(Message.content)
        .order_by(func.count().desc())
        .limit(5)
    ).all()
    activities = [
        f"{item.created_at.strftime('%m-%d %H:%M')} {item.summary}"
        for item in db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(6))
    ]
    failed = []
    for document, library in db.execute(
        select(Document, KnowledgeBase)
        .join(KnowledgeBase, KnowledgeBase.id == Document.knowledge_base_id)
        .where(Document.status == "failed")
        .order_by(Document.id.desc())
        .limit(8)
    ):
        failed.append({"filename": document.original_filename, "knowledge_base": library.name})
    return {
        "knowledge_bases": db.scalar(select(func.count()).select_from(KnowledgeBase)) or 0,
        "documents": db.scalar(select(func.count()).select_from(Document)) or 0,
        "answers": answers,
        "pending_tasks": db.scalar(select(func.count()).select_from(Document).where(Document.status == "uploaded")) or 0,
        "trend": trend,
        "hot_questions": [row[0] for row in hot_rows],
        "activities": activities,
        "failed": failed,
        "llm": _llm_label(db),
        "celery": _celery_label(),
    }


@router.get("/admin/users")
def list_users(
    db: Session = Depends(get_db),
    _admin: User = Depends(get_current_admin),
    q: str = "",
    role: str = "",
    disabled: str = "",
) -> list[dict]:
    query = select(User).order_by(User.id.desc())
    if q.strip():
        query = query.where(User.email.contains(q.strip().lower()))
    if role:
        query = query.where(User.role == role)
    if disabled in {"0", "1"}:
        query = query.where(User.disabled == (disabled == "1"))
    return [_user_public(user) for user in db.scalars(query)]


@router.post("/admin/users", status_code=201)
def create_user(
    body: UserWrite,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> dict:
    if body.role not in ROLES:
        raise HTTPException(status_code=400, detail="角色无效")
    if not password_is_strong(body.password):
        raise HTTPException(status_code=400, detail="密码至少 8 位，并包含字母和数字")
    user = User(
        email=body.email,
        password_hash=hash_password(body.password),
        role=body.role,
        access_limited=body.access_limited,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="邮箱已注册") from None
    db.refresh(user)
    notify(db, user.id, "账号已创建", "管理员已为你创建知答账号。")
    record(db, actor_id=admin.id, action="user_create", object_type="user", object_id=str(user.id), summary=f"创建用户 {user.email}", ip=_ip(request))
    db.commit()
    return _user_public(user)


@router.patch("/admin/users/{user_id}")
def update_user(
    user_id: int,
    body: UserPatch,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> dict:
    user = _user_or_404(db, user_id)
    if body.role is not None:
        if body.role not in ROLES:
            raise HTTPException(status_code=400, detail="角色无效")
        user.role = body.role
    if body.disabled is not None:
        user.disabled = body.disabled
        if body.disabled:
            user.token_version += 1
    if body.access_limited is not None:
        user.access_limited = body.access_limited
    record(db, actor_id=admin.id, action="user_update", object_type="user", object_id=str(user.id), summary=f"更新用户 {user.email}", ip=_ip(request))
    db.commit()
    db.refresh(user)
    return _user_public(user)


@router.post("/admin/users/{user_id}/password")
def reset_password(
    user_id: int,
    body: PasswordReset,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> dict:
    if not password_is_strong(body.password):
        raise HTTPException(status_code=400, detail="密码至少 8 位，并包含字母和数字")
    user = _user_or_404(db, user_id)
    user.password_hash = hash_password(body.password)
    user.token_version += 1
    record(db, actor_id=admin.id, action="password_reset", object_type="user", object_id=str(user.id), summary=f"重置了 {user.email} 的密码", ip=_ip(request))
    db.commit()
    return {"ok": True}


@router.post("/admin/users/{user_id}/logout")
def force_logout(
    user_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> dict:
    user = _user_or_404(db, user_id)
    user.token_version += 1
    record(db, actor_id=admin.id, action="force_logout", object_type="user", object_id=str(user.id), summary=f"强制下线 {user.email}", ip=_ip(request))
    db.commit()
    return {"ok": True}


@router.get("/admin/users/{user_id}/grants")
def list_grants(
    user_id: int,
    db: Session = Depends(get_db),
    _admin: User = Depends(get_current_admin),
) -> list[dict]:
    _user_or_404(db, user_id)
    rows = db.scalars(select(KnowledgeGrant).where(KnowledgeGrant.user_id == user_id))
    return [
        {
            "id": row.id,
            "knowledge_base_id": row.knowledge_base_id,
            "can_manage": row.can_manage,
            "can_download": row.can_download,
        }
        for row in rows
    ]


@router.post("/admin/users/{user_id}/grants", status_code=201)
def save_grant(
    user_id: int,
    body: GrantWrite,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> dict:
    _user_or_404(db, user_id)
    if db.get(KnowledgeBase, body.knowledge_base_id) is None:
        raise HTTPException(status_code=404, detail="知识库不存在")
    grant = db.scalar(
        select(KnowledgeGrant).where(
            KnowledgeGrant.user_id == user_id,
            KnowledgeGrant.knowledge_base_id == body.knowledge_base_id,
        )
    )
    if grant is None:
        grant = KnowledgeGrant(user_id=user_id, knowledge_base_id=body.knowledge_base_id)
        db.add(grant)
    grant.can_manage = body.can_manage
    grant.can_download = body.can_download
    record(
        db,
        actor_id=admin.id,
        action="grant",
        object_type="knowledge_base",
        object_id=str(body.knowledge_base_id),
        summary=f"更新用户 {user_id} 的知识库授权",
        ip=_ip(request),
    )
    db.commit()
    db.refresh(grant)
    return {"id": grant.id, "knowledge_base_id": grant.knowledge_base_id, "can_manage": grant.can_manage, "can_download": grant.can_download}


@router.delete("/admin/grants/{grant_id}", status_code=204)
def delete_grant(
    grant_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> Response:
    grant = db.get(KnowledgeGrant, grant_id)
    if grant is None:
        raise HTTPException(status_code=404, detail="授权不存在")
    record(db, actor_id=admin.id, action="grant_delete", object_type="knowledge_base", object_id=str(grant.knowledge_base_id), summary=f"取消用户 {grant.user_id} 的授权", ip=_ip(request))
    db.delete(grant)
    db.commit()
    return Response(status_code=204)


@router.get("/admin/settings")
def get_settings(db: Session = Depends(get_db), _admin: User = Depends(get_current_admin)) -> dict:
    values = settings_map(db)
    public = {key: values[key] for key in _SETTING_FIELDS}
    key = decrypt_secret(values["llm_api_key"])
    public["llm_api_key_set"] = bool(key)
    public["llm_api_key_last4"] = last4(key)
    public["env_upload_bytes"] = get_max_upload_bytes()
    public["ingest_note"] = _celery_note()
    public["celery"] = _celery_label()
    public["rerank_api_key_set"] = bool(decrypt_secret(values.get("rerank_api_key", "")))
    public["smtp_password_set"] = bool(decrypt_secret(values.get("smtp_password", "")))
    public["metrics_token_set"] = bool(values.get("metrics_token", "").strip())
    public["embedding_fingerprint"] = values.get("embedding_fingerprint", "")
    return public


@router.post("/admin/logo")
def upload_logo(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> dict:
    data = file.file.read(300_001)
    if len(data) > 300_000:
        raise HTTPException(status_code=400, detail="Logo 不能超过 300KB")
    folder = upload_root() / "brand"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "logo"
    target.write_bytes(data)
    put_settings(db, {"logo_path": str(target)}, admin.id)
    db.commit()
    return {"ok": True}


@router.get("/admin/logo")
def brand_logo(db: Session = Depends(get_db), _admin: User = Depends(get_current_admin)):
    from fastapi.responses import FileResponse

    path = Path(settings_map(db).get("logo_path", ""))
    if not path.is_file():
        raise HTTPException(status_code=404, detail="还没有 Logo")
    return FileResponse(path)


@router.put("/admin/settings")
def update_settings(
    body: SettingsWrite,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> dict:
    updates: dict[str, str] = {}
    data = body.model_dump(exclude_unset=True)
    api_key = data.pop("llm_api_key", None)
    rerank_key = data.pop("rerank_api_key", None)
    smtp_password = data.pop("smtp_password", None)
    metrics_token = data.pop("metrics_token", None)
    for key, value in data.items():
        if key not in DEFAULTS or value is None:
            continue
        if isinstance(value, bool):
            updates[key] = "1" if value else "0"
        else:
            updates[key] = str(value).strip()
    if isinstance(api_key, str) and api_key.strip():
        updates["llm_api_key"] = encrypt_secret(api_key.strip())
    if isinstance(rerank_key, str) and rerank_key.strip():
        updates["rerank_api_key"] = encrypt_secret(rerank_key.strip())
    if isinstance(smtp_password, str) and smtp_password.strip():
        updates["smtp_password"] = encrypt_secret(smtp_password.strip())
    if isinstance(metrics_token, str) and metrics_token.strip():
        updates["metrics_token"] = metrics_token.strip()
    put_settings(db, updates, admin.id)
    record(db, actor_id=admin.id, action="settings", object_type="settings", object_id=None, summary="更新了系统设置", ip=_ip(request))
    db.commit()
    return get_settings(db, admin)


@router.get("/admin/audit")
def list_audit(
    db: Session = Depends(get_db),
    _admin: User = Depends(get_current_admin),
    action: str = "",
) -> list[dict]:
    query = select(AuditLog).order_by(AuditLog.id.desc()).limit(200)
    if action.strip():
        query = query.where(AuditLog.action == action.strip())
    return [_audit_public(row) for row in db.scalars(query)]


@router.get("/notifications")
def list_notifications(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    category: str = "",
    priority: str = "",
    q: str = "",
) -> dict:
    query = select(Notification).where(Notification.user_id == user.id).order_by(Notification.id.desc()).limit(50)
    if category.strip():
        query = query.where(Notification.category == category.strip())
    if priority.strip():
        query = query.where(Notification.priority == priority.strip())
    if q.strip():
        query = query.where(Notification.title.contains(q.strip()))
    rows = list(db.scalars(query))
    unread = sum(1 for row in rows if row.read_at is None)
    return {
        "unread": unread,
        "items": [
            {
                "id": row.id,
                "title": row.title,
                "body": row.body,
                "category": row.category,
                "priority": row.priority,
                "link": row.link,
                "read": row.read_at is not None,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ],
    }


@router.post("/notifications/{notification_id}/read")
def read_notification(
    notification_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    row = db.get(Notification, notification_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="通知不存在")
    if row.read_at is None:
        row.read_at = datetime.now(timezone.utc)
        db.commit()
    return {"ok": True}


@router.post("/notifications/read-all")
def read_all_notifications(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    now = datetime.now(timezone.utc)
    rows = db.scalars(select(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None)))
    for row in rows:
        row.read_at = now
    db.commit()
    return {"ok": True}


@router.get("/admin/qa")
def list_qa(
    db: Session = Depends(get_db),
    _admin: User = Depends(get_current_admin),
    vote: str = "",
    knowledge_base_id: int | None = None,
) -> list[dict]:
    messages = list(db.scalars(select(Message).where(Message.role == "assistant").order_by(Message.id.desc()).limit(200)))
    items = []
    for message in messages:
        conversation = db.get(Conversation, message.conversation_id)
        if conversation is None:
            continue
        if knowledge_base_id is not None and conversation.knowledge_base_id != knowledge_base_id:
            continue
        feedback = db.scalar(select(MessageFeedback).where(MessageFeedback.message_id == message.id))
        current_vote = feedback.vote if feedback is not None else ""
        if vote and current_vote != vote:
            continue
        question = db.scalar(
            select(Message.content)
            .where(Message.conversation_id == conversation.id, Message.role == "user", Message.id < message.id)
            .order_by(Message.id.desc())
        )
        review = db.scalar(select(QaReview).where(QaReview.message_id == message.id))
        status = review.status if review is not None else ("pending" if current_vote == "down" else "")
        from app.models.platform import RetrievalTrace

        trace = db.scalar(select(RetrievalTrace).where(RetrievalTrace.message_id == message.id))
        items.append(
            {
                "message_id": message.id,
                "question": question or "",
                "answer": message.content,
                "citations": message.citations or [],
                "retrieval": trace.method if trace is not None else "未记录",
                "score": "未记录",
                "rewrite": trace.rewrite if trace is not None else "未记录",
                "reranker": trace.reranker if trace is not None else "未接入",
                "vector_count": trace.vector_count if trace is not None else 0,
                "keyword_count": trace.keyword_count if trace is not None else 0,
                "latency_ms": trace.latency_ms if trace is not None else None,
                "vote": current_vote,
                "reason": feedback.reason if feedback is not None else None,
                "status": status,
                "note": review.note if review is not None else "",
                "document_hint": review.document_hint if review is not None else "",
                "knowledge_base_id": conversation.knowledge_base_id,
                "created_at": message.created_at.isoformat(),
            }
        )
    return items


@router.patch("/admin/qa/{message_id}")
def update_qa(
    message_id: int,
    body: QaPatch,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> dict:
    message = db.get(Message, message_id)
    if message is None or message.role != "assistant":
        raise HTTPException(status_code=404, detail="回答不存在")
    review = db.scalar(select(QaReview).where(QaReview.message_id == message.id))
    if review is None:
        review = QaReview(message_id=message.id, status=body.status)
        db.add(review)
    review.status = body.status
    review.note = body.note.strip() if body.note else None
    review.document_hint = body.document_hint.strip() if body.document_hint else None
    review.updated_by = admin.id
    review.updated_at = datetime.now(timezone.utc)
    record(db, actor_id=admin.id, action="qa_review", object_type="message", object_id=str(message.id), summary=f"问答处理状态改为 {body.status}", ip=_ip(request))
    db.commit()
    return {"ok": True, "status": review.status}


@router.get("/admin/tasks")
def list_tasks(db: Session = Depends(get_db), _admin: User = Depends(get_current_admin)) -> dict:
    counts = {"uploaded": 0, "ready": 0, "failed": 0}
    for status, count in db.execute(select(Document.status, func.count()).group_by(Document.status)):
        if status in counts:
            counts[status] = count
    items = []
    rows = db.execute(
        select(Document, KnowledgeBase)
        .join(KnowledgeBase, KnowledgeBase.id == Document.knowledge_base_id)
        .order_by(Document.id.desc())
        .limit(100)
    )
    for document, library in rows:
        items.append(
            {
                "id": document.id,
                "filename": document.original_filename,
                "knowledge_base": library.name,
                "status": document.status,
                "created_at": document.created_at.isoformat(),
            }
        )
    from app.jobs import queue_depth
    from app.models.platform import IndexJob

    job_rows = db.execute(
        select(IndexJob, Document, KnowledgeBase)
        .join(Document, Document.id == IndexJob.document_id)
        .join(KnowledgeBase, KnowledgeBase.id == Document.knowledge_base_id)
        .order_by(IndexJob.id.desc())
        .limit(30)
    )
    jobs = [
        {
            "id": job.id,
            "filename": document.original_filename,
            "knowledge_base": library.name,
            "stage": job.stage,
            "detail": job.detail,
            "created_at": job.created_at.isoformat(),
        }
        for job, document, library in job_rows
    ]
    return {
        "celery": _celery_label(),
        "queue_depth": queue_depth(db),
        "note": _celery_note(),
        "counts": counts,
        "items": items,
        "jobs": jobs,
    }


@router.get("/admin/monitor")
def monitor(db: Session = Depends(get_db), _admin: User = Depends(get_current_admin)) -> dict:
    counts = {"uploaded": 0, "ready": 0, "failed": 0}
    for status, count in db.execute(select(Document.status, func.count()).group_by(Document.status)):
        if status in counts:
            counts[status] = count
    return {
        "process": snapshot(),
        "postgres": check_postgres(),
        "redis": check_redis(),
        "celery": _celery_label(),
        "llm": _llm_label(db),
        "llm_usage": llm_snapshot(),
        "documents": counts,
        "host": _host_snapshot(),
        "alerts": _open_alerts(db),
        "cost": _cost_label(db),
    }


@router.get("/admin/exports/history")
def export_history(db: Session = Depends(get_db), _admin: User = Depends(get_current_admin)) -> list[dict]:
    now = datetime.now(timezone.utc)
    rows = db.scalars(select(ExportRecord).order_by(ExportRecord.id.desc()).limit(50))
    return [
        {
            "id": row.id,
            "kind": row.kind,
            "detail": row.detail,
            "expired": row.expires_at <= now,
            "expires_at": row.expires_at.isoformat(),
            "created_at": row.created_at.isoformat(),
        }
        for row in rows
    ]


@router.get("/admin/exports/{kind}")
def export_table(
    kind: str,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin),
    knowledge_base_id: int | None = None,
    user_id: int | None = None,
    start: str = "",
    end: str = "",
    file_format: str = "csv",
) -> Response:
    builders = {
        "documents": _export_documents,
        "users": _export_users,
        "qa": _export_qa,
        "feedback": _export_feedback,
        "audit": _export_audit,
    }
    builder = builders.get(kind)
    if builder is None:
        raise HTTPException(status_code=404, detail="没有这种导出")
    rows = _filter_export(builder(db), knowledge_base_id, user_id, start, end)
    record(db, actor_id=admin.id, action="export", object_type="export", object_id=kind, summary=f"导出 {kind}", ip=_ip(request))
    days = setting_int(settings_map(db), "export_days", 7)
    db.add(
        ExportRecord(
            kind=kind,
            actor_id=admin.id,
            detail=f"{file_format} {len(rows)} 行",
            expires_at=datetime.now(timezone.utc) + timedelta(days=days),
        )
    )
    db.commit()
    if file_format == "xls":
        return _excel(f"{kind}.xls", rows)
    return _csv(f"{kind}.csv", rows)


@router.get("/admin/backups")
def list_backups(db: Session = Depends(get_db), _admin: User = Depends(get_current_admin)) -> list[dict]:
    rows = db.scalars(select(BackupRecord).order_by(BackupRecord.id.desc()).limit(20))
    return [_backup_public(row) for row in rows]


@router.post("/admin/backups", status_code=201)
def create_backup(
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> dict:
    root = upload_root()
    folder = root.parent / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    path = folder / f"files-{stamp}.zip"
    dump_path = folder / f"database-{stamp}.sql"
    dumped = _try_pg_dump(dump_path)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        if root.exists():
            for file in root.rglob("*"):
                if file.is_file():
                    archive.write(file, file.relative_to(root).as_posix())
        if dumped:
            archive.write(dump_path, "database.sql")
    if dump_path.exists():
        dump_path.unlink()
    if dumped:
        status = "complete"
        detail = "已打包上传文件，并包含 pg_dump 生成的 database.sql。"
    else:
        status = "files_only"
        detail = "已打包上传目录中的原始文件。数据库转储未执行：没有调用 pg_dump，不能把这次备份当作完整数据库恢复。"
    import hashlib

    saved = BackupRecord(
        status=status,
        file_path=str(path),
        size_bytes=path.stat().st_size,
        actor_id=admin.id,
        detail=detail,
        checksum=hashlib.sha256(path.read_bytes()).hexdigest(),
    )
    db.add(saved)
    record(db, actor_id=admin.id, action="backup", object_type="backup", object_id=None, summary="创建了文件备份", ip=_ip(request))
    db.commit()
    db.refresh(saved)
    return _backup_public(saved)


@router.get("/admin/backups/{backup_id}/file")
def download_backup(
    backup_id: int,
    db: Session = Depends(get_db),
    _admin: User = Depends(get_current_admin),
):
    from fastapi.responses import FileResponse

    saved = db.get(BackupRecord, backup_id)
    if saved is None or not Path(saved.file_path).is_file():
        raise HTTPException(status_code=404, detail="备份文件不存在")
    return FileResponse(saved.file_path, filename=Path(saved.file_path).name)


@router.post("/admin/backups/{backup_id}/restore")
def restore_backup(
    backup_id: int,
    body: RestoreWrite,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> dict:
    if body.confirm != "恢复文件":
        raise HTTPException(status_code=400, detail="请输入确认文字：恢复文件")
    create_backup(request, db, admin)
    saved = db.get(BackupRecord, backup_id)
    if saved is None:
        raise HTTPException(status_code=404, detail="备份不存在")
    path = Path(saved.file_path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="备份文件不存在")
    root = upload_root()
    root.mkdir(parents=True, exist_ok=True)
    sql_bytes: bytes | None = None
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            if info.filename == "database.sql":
                sql_bytes = archive.read(info)
                continue
            target = (root / info.filename).resolve()
            if not target.is_relative_to(root):
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source:
                target.write_bytes(source.read())
    database_note = _restore_database(sql_bytes)
    record(db, actor_id=admin.id, action="restore", object_type="backup", object_id=str(saved.id), summary="从备份恢复了上传文件", ip=_ip(request))
    db.commit()
    return {"ok": True, "detail": f"已恢复上传文件。{database_note}"}


def _try_pg_dump(target: Path) -> bool:
    url = get_database_url()
    if not url or not url.startswith("postgres") or shutil.which("pg_dump") is None:
        return False
    result = subprocess.run(
        ["pg_dump", "--dbname", url, "--file", str(target)],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0 and target.is_file()


def _restore_database(sql_bytes: bytes | None) -> str:
    if not sql_bytes:
        return "这次备份里没有数据库转储，数据库没有被改动。"
    url = get_database_url()
    if not url or shutil.which("psql") is None:
        return "备份里有 database.sql，但这台机器没有 psql，数据库没有被改动。"
    result = subprocess.run(["psql", url], input=sql_bytes, capture_output=True, check=False)
    if result.returncode != 0:
        return "数据库恢复失败，上传文件已恢复。数据库可能只恢复了一部分，请检查服务器日志。"
    return "已用备份里的 database.sql 恢复数据库。"


def _user_or_404(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="用户不存在")
    return user


def _user_public(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "role": user.role,
        "disabled": user.disabled,
        "access_limited": user.access_limited,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
    }


def _audit_public(row: AuditLog) -> dict:
    return {
        "id": row.id,
        "actor_id": row.actor_id,
        "action": row.action,
        "object_type": row.object_type,
        "object_id": row.object_id,
        "summary": row.summary,
        "ip": row.ip,
        "created_at": row.created_at.isoformat(),
    }


def _backup_public(row: BackupRecord) -> dict:
    return {
        "id": row.id,
        "status": row.status,
        "size_bytes": row.size_bytes,
        "detail": row.detail,
        "checksum": row.checksum or "",
        "created_at": row.created_at.isoformat(),
    }


def _celery_label() -> str:
    from app.celery_app import celery_label

    return celery_label()


def _celery_note() -> str:
    from app.celery_app import celery_note

    return celery_note()


def _llm_label(db: Session) -> str:
    values = settings_map(db)
    saved = bool(values["llm_base_url"].strip() and decrypt_secret(values["llm_api_key"]))
    env = bool(get_llm_base_url() and get_llm_api_key())
    model = values["llm_model"].strip() or get_llm_model()
    if saved or env:
        return f"已配置（{model}），未做连通性探测"
    return "待接入"


def _filter_export(
    rows: list[list[str]],
    knowledge_base_id: int | None,
    user_id: int | None,
    start: str,
    end: str,
) -> list[list[str]]:
    if len(rows) < 2:
        return rows
    header = rows[0]
    kept = [header]
    for row in rows[1:]:
        data = dict(zip(header, row, strict=False))
        if knowledge_base_id is not None and "knowledge_base_id" in data and data["knowledge_base_id"] != str(knowledge_base_id):
            continue
        if user_id is not None and data.get("user_id") not in {None, str(user_id)} and "user_id" in data:
            continue
        if user_id is not None and "actor_id" in data and data["actor_id"] != str(user_id):
            continue
        created = data.get("created_at", "")
        if start and created and created < start:
            continue
        if end and created and created > end + "T23:59:59":
            continue
        kept.append(row)
    return kept


def _excel(filename: str, rows: list[list[str]]) -> Response:
    body = [
        '<?xml version="1.0"?>',
        '<?mso-application progid="Excel.Sheet"?>',
        '<Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet" xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet">',
        "<Worksheet><Table>",
    ]
    for row in rows:
        cells = "".join(f"<Cell><Data ss:Type=\"String\">{_xml(cell)}</Data></Cell>" for cell in row)
        body.append(f"<Row>{cells}</Row>")
    body.append("</Table></Worksheet></Workbook>")
    return Response(
        content="\n".join(body),
        media_type="application/vnd.ms-excel",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _xml(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _csv(filename: str, rows: list[list[str]]) -> Response:
    buffer = io.StringIO()
    csv.writer(buffer).writerows(rows)
    content = "\ufeff" + buffer.getvalue()
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _export_documents(db: Session) -> list[list[str]]:
    rows = [["id", "knowledge_base", "filename", "status", "size_bytes", "created_at"]]
    for document, library in db.execute(
        select(Document, KnowledgeBase).join(KnowledgeBase, KnowledgeBase.id == Document.knowledge_base_id)
    ):
        rows.append([str(document.id), library.name, document.original_filename, document.status, str(document.size_bytes), document.created_at.isoformat()])
    return rows


def _export_users(db: Session) -> list[list[str]]:
    rows = [["id", "email", "role", "disabled", "access_limited", "last_login_at"]]
    for user in db.scalars(select(User).order_by(User.id)):
        rows.append([
            str(user.id),
            user.email,
            user.role,
            "1" if user.disabled else "0",
            "1" if user.access_limited else "0",
            user.last_login_at.isoformat() if user.last_login_at else "",
        ])
    return rows


def _export_qa(db: Session) -> list[list[str]]:
    rows = [["message_id", "question", "answer", "knowledge_base_id"]]
    for message in db.scalars(select(Message).where(Message.role == "assistant").order_by(Message.id)):
        conversation = db.get(Conversation, message.conversation_id)
        question = db.scalar(
            select(Message.content).where(
                Message.conversation_id == message.conversation_id,
                Message.role == "user",
                Message.id < message.id,
            ).order_by(Message.id.desc())
        )
        rows.append([str(message.id), question or "", message.content, str(conversation.knowledge_base_id if conversation else "")])
    return rows


def _export_feedback(db: Session) -> list[list[str]]:
    rows = [["message_id", "user_id", "vote", "reason", "created_at"]]
    for item in db.scalars(select(MessageFeedback).order_by(MessageFeedback.id)):
        rows.append([str(item.message_id), str(item.user_id), item.vote, item.reason or "", item.created_at.isoformat()])
    return rows


@router.post("/admin/announcements", status_code=201)
def announce(
    body: AnnounceWrite,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> dict:
    users = list(db.scalars(select(User).where(User.disabled.is_(False))))
    for person in users:
        notify(db, person.id, body.title, body.body, category="announcement", priority=body.priority, link="/")
    record(db, actor_id=admin.id, action="announce", object_type="notification", object_id=None, summary=f"发布公告：{body.title}", ip=_ip(request))
    db.commit()
    return {"ok": True, "count": len(users)}


@router.post("/admin/users/{user_id}/anonymize")
def anonymize_user(
    user_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> dict:
    user = _user_or_404(db, user_id)
    if user.id == admin.id:
        raise HTTPException(status_code=400, detail="不能注销当前登录的管理员")
    user.email = f"removed-{user.id}@invalid.local"
    user.disabled = True
    user.token_version += 1
    for grant in db.scalars(select(KnowledgeGrant).where(KnowledgeGrant.user_id == user.id)):
        db.delete(grant)
    record(db, actor_id=admin.id, action="anonymize", object_type="user", object_id=str(user.id), summary="注销并脱敏了一个账号", ip=_ip(request))
    db.commit()
    return {"ok": True}


@router.post("/admin/backups/{backup_id}/drill")
def drill_backup(
    backup_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> dict:
    import hashlib

    saved = db.get(BackupRecord, backup_id)
    if saved is None or not Path(saved.file_path).is_file():
        raise HTTPException(status_code=404, detail="备份文件不存在")
    path = Path(saved.file_path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    zip_ok = zipfile.is_zipfile(path)
    checksum_ok = bool(saved.checksum) and saved.checksum == digest
    record(
        db,
        actor_id=admin.id,
        action="backup_drill",
        object_type="backup",
        object_id=str(saved.id),
        summary="做了备份完整性演练，没有恢复数据",
        ip=_ip(request),
    )
    db.commit()
    return {
        "ok": zip_ok and (checksum_ok or not saved.checksum),
        "zip_ok": zip_ok,
        "checksum_ok": checksum_ok if saved.checksum else None,
        "checksum": saved.checksum or "未记录",
    }


@router.get("/metrics")
def metrics(request: Request, db: Session = Depends(get_db)) -> Response:
    token = settings_map(db).get("metrics_token", "").strip()
    if not token:
        raise HTTPException(status_code=404, detail="指标未开放")
    if request.headers.get("authorization") != f"Bearer {token}":
        raise HTTPException(status_code=401, detail="指标令牌不正确")
    current = snapshot()
    usage = llm_snapshot()
    lines = [
        "# HELP smartkb_requests HTTP requests since this process started",
        f"smartkb_requests {current['requests']}",
        f"smartkb_error_rate {current['error_rate']}",
        f"smartkb_llm_calls {usage['calls']}",
        f"smartkb_llm_failures {usage['failures']}",
        f"smartkb_llm_tokens {usage['tokens']}",
    ]
    return Response("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")


def maybe_scheduled_backup(db: Session) -> None:
    hours = setting_int(settings_map(db), "backup_interval_hours", 0)
    if hours <= 0:
        return
    latest = db.scalar(select(BackupRecord).order_by(BackupRecord.id.desc()))
    now = datetime.now(timezone.utc)
    if latest is not None and latest.created_at > now - timedelta(hours=hours):
        return
    admin = db.scalar(select(User).where(User.role == "admin", User.disabled.is_(False)))
    if admin is None:
        return
    create_backup_for(db, admin.id, None)


def create_backup_for(db: Session, actor_id: int, ip: str | None) -> BackupRecord:
    """Used by the hourly timer. The HTTP route keeps its own request object."""
    from types import SimpleNamespace

    fake = SimpleNamespace(client=SimpleNamespace(host=ip) if ip else None)
    body = create_backup(fake, db, db.get(User, actor_id))  # type: ignore[arg-type]
    saved = db.get(BackupRecord, body["id"])
    if saved is None:
        raise RuntimeError("备份没有写入")
    return saved


def _host_snapshot() -> dict:
    from app.host import host_snapshot

    return host_snapshot(upload_root())


def _cost_label(db: Session) -> str:
    price = setting_float(settings_map(db), "price_per_1k")
    tokens = llm_snapshot()["tokens"]
    if price is None:
        return "未配置"
    return f"估算 {round(tokens / 1000 * price, 4)}"


def _open_alerts(db: Session) -> list[dict]:
    _raise_alerts(db)
    rows = db.scalars(select(Alert).where(Alert.status == "open").order_by(Alert.id.desc()).limit(20))
    return [
        {
            "id": row.id,
            "metric": row.metric,
            "value": row.value,
            "threshold": row.threshold,
            "status": row.status,
            "created_at": row.created_at.isoformat(),
        }
        for row in rows
    ]


def _raise_alerts(db: Session) -> None:
    values = settings_map(db)
    host = _host_snapshot()
    checks = {
        "cpu": (host.get("cpu"), values.get("alert_cpu", "")),
        "disk": (host.get("disk_percent"), values.get("alert_disk", "")),
        "error_rate": (snapshot()["error_rate"] * 100, values.get("alert_error_rate", "")),
    }
    now = datetime.now(timezone.utc)
    for metric, (current, raw) in checks.items():
        if not str(raw).strip() or not isinstance(current, (int, float)):
            continue
        try:
            threshold = float(raw)
        except ValueError:
            continue
        if current < threshold:
            continue
        recent = db.scalar(
            select(Alert).where(Alert.metric == metric, Alert.status == "open", Alert.created_at > now - timedelta(hours=1))
        )
        if recent is not None:
            continue
        db.add(Alert(metric=metric, value=str(current), threshold=str(threshold), status="open"))
    db.commit()


def _export_audit(db: Session) -> list[list[str]]:
    rows = [["id", "actor_id", "action", "summary", "created_at"]]
    for item in db.scalars(select(AuditLog).order_by(AuditLog.id)):
        rows.append([str(item.id), str(item.actor_id or ""), item.action, item.summary, item.created_at.isoformat()])
    return rows
