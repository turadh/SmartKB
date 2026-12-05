"""User account stored by the authentication phase."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, false
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

ROLE_AGENT = "agent"
ROLE_ADMIN = "admin"
ROLE_KB_ADMIN = "kb_admin"
ROLES = {ROLE_AGENT, ROLE_ADMIN, ROLE_KB_ADMIN}


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default=ROLE_AGENT)
    disabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    access_limited: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    token_version: Mapped[int] = mapped_column(nullable=False, default=0, server_default="0")
    failed_login_count: Mapped[int] = mapped_column(nullable=False, default=0, server_default="0")
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
