"""Queue document indexing. Tests run the job immediately.

Outside tests, enqueue writes index_jobs and hands the job id to Celery.
A separate worker process performs parsing and embedding. The in-process
thread queue is gone, so nothing is indexed until that worker is running.
"""

from __future__ import annotations

import os
import threading
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import DatabaseNotConfiguredError, get_session_factory
from app.ingest import IngestError, ingest_document
from app.job_state import cancelled, clear_cancel
from app.models.knowledge_base import Document
from app.models.platform import IndexJob
from app.redis_client import cache_eval
from app.settings_store import setting_int, settings_map

_SLOT_KEY = "smartkb:ingest:running"
_ACQUIRE = """
local n = redis.call('INCR', KEYS[1])
redis.call('EXPIRE', KEYS[1], 86400)
if n > tonumber(ARGV[1]) then
  redis.call('DECR', KEYS[1])
  return 0
end
return 1
"""
_RELEASE = """
local n = redis.call('DECR', KEYS[1])
if n < 0 then
  redis.call('SET', KEYS[1], 0)
  redis.call('EXPIRE', KEYS[1], 86400)
end
return n
"""


def sync_jobs() -> bool:
    return os.getenv("SMARTKB_SYNC_JOBS") == "1"


def enqueue(session: Session, document: Document) -> IndexJob:
    clear_cancel(document.id)
    job = IndexJob(document_id=document.id, stage="queued")
    document.status = "queued"
    session.add(job)
    session.commit()
    session.refresh(job)
    if sync_jobs():
        run_job(session, job.id)
        session.refresh(job)
        return job
    try:
        from app.celery_app import index_document

        index_document.delay(job.id)
    except Exception:
        _finish(session, job, document, "failed", "Celery 未连接，任务没有送出")
        session.refresh(job)
    return job


def run_job(session: Session, job_id: int) -> None:
    job = session.get(IndexJob, job_id)
    if job is None:
        return
    document = session.get(Document, job.document_id)
    if document is None or job.stage == "cancelled":
        return
    if cancelled(document.id):
        _finish(session, job, document, "cancelled", "入库已取消")
        document.status = "uploaded"
        session.commit()
        return
    job.stage = "parsing"
    job.started_at = datetime.now(timezone.utc)
    document.status = "parsing"
    session.commit()

    def on_stage(stage: str) -> None:
        job.stage = stage
        document.status = stage
        session.commit()

    try:
        ingest_document(session, document, on_stage=on_stage)
    except IngestError as exc:
        stage = "cancelled" if exc.message == "入库已取消" else "failed"
        _finish(session, job, document, stage, exc.message)
        return
    _finish(session, job, document, "done", None)


def queue_depth(session: Session) -> int:
    waiting = session.scalar(select(func.count()).select_from(IndexJob).where(IndexJob.stage == "queued")) or 0
    return int(waiting)


def _finish(session: Session, job: IndexJob, document: Document, stage: str, detail: str | None) -> None:
    job.stage = stage
    job.detail = detail
    job.finished_at = datetime.now(timezone.utc)
    if stage == "failed":
        document.status = "failed"
    session.commit()


def try_acquire_slot() -> bool:
    """True when this job may start. Redis missing means one local worker may proceed."""
    result = cache_eval(_ACQUIRE, [_SLOT_KEY], [str(_limit())])
    if result is None:
        return True
    return result == 1


def release_slot() -> None:
    cache_eval(_RELEASE, [_SLOT_KEY], [])


def _limit() -> int:
    try:
        session = get_session_factory()()
    except DatabaseNotConfiguredError:
        return 1
    try:
        return max(1, setting_int(settings_map(session), "ingest_concurrency", 1))
    finally:
        session.close()


def start_recycle_timer() -> None:
    """Purge expired recycle rows about once an hour. Opening the bin also purges."""
    if sync_jobs():
        return

    def loop() -> None:
        while True:
            threading.Event().wait(3600)
            try:
                session = get_session_factory()()
            except DatabaseNotConfiguredError:
                continue
            try:
                from app.recycle import purge_expired
                from app.routers.platform import maybe_scheduled_backup

                purge_expired(session)
                maybe_scheduled_backup(session)
            finally:
                session.close()

    threading.Thread(target=loop, name="smartkb-recycle", daemon=True).start()
