"""Celery application. The API publishes jobs; a separate worker runs them.

Start the worker from the backend directory:

    .venv\\Scripts\\python.exe run_worker.py

The monitor says 已连接 only while that process is refreshing its heartbeat.
"""

from __future__ import annotations

import threading
import time

from celery import Celery
from celery.signals import worker_ready

from app.config import get_redis_url
from app.redis_client import cache_get, cache_set

HEARTBEAT_KEY = "smartkb:celery:heartbeat"
_heartbeat_started = False

celery_app = Celery("smartkb", broker=get_redis_url() or "redis://127.0.0.1:6379/0")
celery_app.conf.update(
    task_ignore_result=True,
    task_acks_late=True,
    task_publish_retry=False,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    broker_connection_timeout=2,
)


def worker_connected() -> bool:
    return cache_get(HEARTBEAT_KEY) == "1"


def celery_label() -> str:
    return "已连接" if worker_connected() else "未接入"


def celery_note() -> str:
    if worker_connected():
        return "入库由单独的 Celery Worker 执行，任务状态写在数据库里。并发数会限制同时进行的入库。"
    return "入库任务会交给 Celery Worker。当前没有工人应答，所以显示未接入。在 backend 目录运行 python run_worker.py 后才会开始解析和向量化。"


@celery_app.task(bind=True, name="smartkb.index_document", max_retries=300)
def index_document(self, job_id: int) -> None:
    from app.db import get_session_factory
    from app.jobs import release_slot, run_job, try_acquire_slot

    if not try_acquire_slot():
        raise self.retry(countdown=2)
    try:
        session = get_session_factory()()
        try:
            run_job(session, job_id)
        finally:
            session.close()
    finally:
        release_slot()


def _beat() -> None:
    while True:
        cache_set(HEARTBEAT_KEY, "1", 20)
        time.sleep(8)


@worker_ready.connect
def _start_heartbeat(**_kwargs: object) -> None:
    global _heartbeat_started
    if _heartbeat_started:
        return
    _heartbeat_started = True
    threading.Thread(target=_beat, name="smartkb-celery-heartbeat", daemon=True).start()
