"""Register, login, and the protected current-user endpoint."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit import record
from app.config import get_jwt_expire_minutes
from app.db import get_db
from app.models.user import ROLE_ADMIN, ROLE_AGENT, User
from app.schemas.auth import Credentials, TokenResponse, UserPublic
from app.security import (
    InvalidTokenError,
    JwtNotConfiguredError,
    create_access_token,
    hash_password,
    password_is_strong,
    read_access_token,
    verify_password,
)
from app.settings_store import setting_int, settings_map

router = APIRouter(tags=["auth"])


def get_current_user(
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
) -> User:
    """Require `Authorization: Bearer <token>`. Missing or bad tokens are 401."""
    if authorization is None or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="未登录", headers={"WWW-Authenticate": "Bearer"})
    token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise HTTPException(status_code=401, detail="未登录", headers={"WWW-Authenticate": "Bearer"})
    try:
        payload = read_access_token(token)
        user_id = int(payload["sub"])
    except (JwtNotConfiguredError, InvalidTokenError, ValueError) as exc:
        if isinstance(exc, JwtNotConfiguredError):
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        raise HTTPException(status_code=401, detail="登录已失效，请重新登录。") from exc
    user = db.get(User, user_id)
    if user is None or user.disabled:
        raise HTTPException(status_code=401, detail="登录已失效，请重新登录。")
    version = int(payload.get("ver", 0))
    if version != user.token_version:
        raise HTTPException(status_code=401, detail="登录已失效，请重新登录。")
    if user.role != ROLE_ADMIN and settings_map(db).get("maintenance") == "1":
        raise HTTPException(status_code=503, detail="系统维护中")
    return user


@router.post("/auth/register", response_model=UserPublic, status_code=201)
def register(body: Credentials, db: Session = Depends(get_db)) -> User:
    if not password_is_strong(body.password):
        raise HTTPException(status_code=400, detail="密码至少 8 位，并包含字母和数字")
    user = User(email=body.email, password_hash=hash_password(body.password), role=ROLE_AGENT)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="邮箱已注册") from None
    db.refresh(user)
    return user


@router.post("/auth/login", response_model=TokenResponse)
def login(body: Credentials, request: Request, db: Session = Depends(get_db)) -> TokenResponse:
    values = settings_map(db)
    user = db.scalar(select(User).where(User.email == body.email))
    now = datetime.now(timezone.utc)
    ip = request.client.host if request.client else None
    if user is not None and user.locked_until is not None and user.locked_until > now:
        record(db, actor_id=user.id, action="login_locked", object_type="user", object_id=str(user.id), summary="登录仍在锁定期", ip=ip)
        db.commit()
        raise HTTPException(status_code=401, detail="邮箱或密码不正确")
    if user is None or not verify_password(body.password, user.password_hash):
        if user is not None:
            user.failed_login_count += 1
            threshold = setting_int(values, "login_fail_threshold", 5)
            if user.failed_login_count >= threshold:
                minutes = setting_int(values, "login_lock_minutes", 15)
                user.locked_until = now + timedelta(minutes=minutes)
                user.failed_login_count = 0
        record(
            db,
            actor_id=user.id if user is not None else None,
            action="login_failed",
            object_type="user",
            object_id=str(user.id) if user is not None else None,
            summary="登录失败",
            ip=ip,
        )
        db.commit()
        raise HTTPException(status_code=401, detail="邮箱或密码不正确")
    if user.disabled:
        record(db, actor_id=user.id, action="login_disabled", object_type="user", object_id=str(user.id), summary="停用账号尝试登录", ip=ip)
        db.commit()
        raise HTTPException(status_code=401, detail="邮箱或密码不正确")
    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
    record(db, actor_id=user.id, action="login", object_type="user", object_id=str(user.id), summary="登录成功", ip=ip)
    db.commit()
    minutes = setting_int(values, "session_minutes", 0) or None
    if minutes is None:
        minutes = get_jwt_expire_minutes()
    try:
        token = create_access_token(user.id, user.role, user.token_version, minutes)
    except JwtNotConfiguredError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return TokenResponse(access_token=token)


class PasswordChange(BaseModel):
    old_password: str = Field(min_length=8, max_length=72)
    new_password: str = Field(min_length=8, max_length=72)


@router.post("/auth/password", response_model=TokenResponse)
def change_password(
    body: PasswordChange,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> TokenResponse:
    if not verify_password(body.old_password, user.password_hash):
        raise HTTPException(status_code=400, detail="原密码不正确")
    if not password_is_strong(body.new_password):
        raise HTTPException(status_code=400, detail="密码至少 8 位，并包含字母和数字")
    user.password_hash = hash_password(body.new_password)
    user.token_version += 1
    ip = request.client.host if request.client else None
    record(db, actor_id=user.id, action="password_change", object_type="user", object_id=str(user.id), summary="用户修改了密码", ip=ip)
    db.commit()
    values = settings_map(db)
    minutes = setting_int(values, "session_minutes", 0) or get_jwt_expire_minutes()
    token = create_access_token(user.id, user.role, user.token_version, minutes)
    return TokenResponse(access_token=token)


@router.get("/auth/me", response_model=UserPublic)
def me(user: User = Depends(get_current_user)) -> User:
    return user
