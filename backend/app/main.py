"""FastAPI app: health, accounts, knowledge bases, and chat."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from app.db import check_postgres
from app.observe import AccessLogMiddleware
from app.redis_client import check_redis
from app.routers.auth import router as auth_router
from app.routers.chat import router as chat_router
from app.routers.knowledge import router as knowledge_router
from app.routers.platform import router as platform_router

app = FastAPI(title="SmartKB", version="0.9.0")


@app.on_event("startup")
def _start_background_jobs() -> None:
    from app.jobs import start_recycle_timer

    start_recycle_timer()
app.add_middleware(AccessLogMiddleware)
app.include_router(auth_router)
app.include_router(knowledge_router)
app.include_router(chat_router)
app.include_router(platform_router)


_EN = {
    "需要管理员权限": "Administrator permission is required",
    "知识库不存在": "The library does not exist",
    "文档不存在": "The document does not exist",
    "邮箱或密码不正确": "The email or password is incorrect",
    "文件超过大小限制": "The file is larger than the limit",
    "请选择文件": "Choose a file",
}


@app.exception_handler(HTTPException)
async def translate_error(request: Request, exc: HTTPException) -> JSONResponse:
    detail = exc.detail
    language = request.headers.get("accept-language", "")
    if language.startswith("en") and isinstance(detail, str):
        detail = _EN.get(detail, detail)
    return JSONResponse(status_code=exc.status_code, content={"detail": detail})


@app.get("/health")
def health() -> dict:
    """Liveness: this process can answer HTTP. Does not use Postgres or Redis."""
    return {"status": "ok"}


@app.get("/health/ready")
def ready() -> JSONResponse:
    """Readiness: Postgres and Redis must both answer before this is 200."""
    postgres = check_postgres()
    redis = check_redis()
    is_ready = postgres["connected"] and redis["connected"]
    body = {
        "ready": is_ready,
        "postgres": postgres,
        "redis": redis,
    }
    status_code = 200 if is_ready else 503
    return JSONResponse(content=body, status_code=status_code)
