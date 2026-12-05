"""Knowledge-base access. Super admins skip grants.

A user with access_limited can only use knowledge bases listed in knowledge_grants.
Everyone else keeps the previous behavior: any signed-in user can read.
"""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.platform import KnowledgeGrant
from app.models.user import ROLE_ADMIN, ROLE_KB_ADMIN, User


def grant_for(db: Session, user_id: int, knowledge_base_id: int) -> KnowledgeGrant | None:
    return db.scalar(
        select(KnowledgeGrant).where(
            KnowledgeGrant.user_id == user_id,
            KnowledgeGrant.knowledge_base_id == knowledge_base_id,
        )
    )


def ensure_library(db: Session, user: User, knowledge_base_id: int) -> None:
    if user.role == ROLE_ADMIN or not user.access_limited:
        return
    if grant_for(db, user.id, knowledge_base_id) is None:
        raise HTTPException(status_code=404, detail="知识库不存在")


def ensure_download(db: Session, user: User, knowledge_base_id: int) -> None:
    ensure_library(db, user, knowledge_base_id)
    if user.role == ROLE_ADMIN or not user.access_limited:
        return
    grant = grant_for(db, user.id, knowledge_base_id)
    if grant is None or not grant.can_download:
        raise HTTPException(status_code=403, detail="没有下载权限")


def ensure_library_writer(db: Session, user: User, knowledge_base_id: int) -> None:
    if user.role == ROLE_ADMIN:
        return
    if user.role == ROLE_KB_ADMIN:
        grant = grant_for(db, user.id, knowledge_base_id)
        if grant is not None and grant.can_manage:
            return
    raise HTTPException(status_code=403, detail="需要管理员权限")
