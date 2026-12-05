"""Password hashing and JWT creation. Tokens never contain the password."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.config import get_jwt_expire_minutes, get_jwt_secret

JWT_ALGORITHM = "HS256"


class JwtNotConfiguredError(RuntimeError):
    """Raised when a token is requested but JWT_SECRET is missing."""


class InvalidTokenError(RuntimeError):
    """Raised when a token is missing, expired, or signed with another secret."""


def hash_password(password: str) -> str:
    hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt())
    return hashed.decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def password_is_strong(password: str) -> bool:
    """At least one letter and one digit. Length is checked by the request schema."""
    return any(character.isalpha() for character in password) and any(character.isdigit() for character in password)


def create_access_token(user_id: int, role: str, token_version: int = 0, expire_minutes: int | None = None) -> str:
    secret = _require_secret()
    now = datetime.now(timezone.utc)
    minutes = get_jwt_expire_minutes() if expire_minutes is None else expire_minutes
    payload = {
        "sub": str(user_id),
        "role": role,
        "ver": token_version,
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
    }
    return jwt.encode(payload, secret, algorithm=JWT_ALGORITHM)


def read_access_token(token: str) -> dict:
    secret = _require_secret()
    try:
        payload = jwt.decode(token, secret, algorithms=[JWT_ALGORITHM])
    except jwt.PyJWTError as exc:
        raise InvalidTokenError("登录已失效，请重新登录。") from exc
    if not isinstance(payload, dict) or "sub" not in payload:
        raise InvalidTokenError("登录已失效，请重新登录。")
    return payload


def _require_secret() -> str:
    secret = get_jwt_secret()
    if secret is None:
        raise JwtNotConfiguredError(
            "JWT_SECRET is not configured. Set it before registering or logging in."
        )
    return secret
