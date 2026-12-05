"""Dependencies that build on the existing login check."""

from __future__ import annotations

from fastapi import Depends, HTTPException

from app.models.user import ROLE_ADMIN, User
from app.routers.auth import get_current_user


def get_current_admin(user: User = Depends(get_current_user)) -> User:
    """Allow only an admin. Missing tokens stay 401 from get_current_user."""
    if user.role != ROLE_ADMIN:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    return user
