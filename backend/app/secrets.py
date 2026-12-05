"""Hide model API keys at rest. The JWT secret is the encryption key."""

from __future__ import annotations

import base64
import hashlib

from app.config import get_jwt_secret


def encrypt_secret(plain: str) -> str:
    key = _key()
    if key is None:
        raise RuntimeError("JWT_SECRET is not configured")
    mixed = bytes(byte ^ key[index % len(key)] for index, byte in enumerate(plain.encode("utf-8")))
    return base64.urlsafe_b64encode(mixed).decode("ascii")


def decrypt_secret(stored: str) -> str | None:
    if not stored:
        return None
    key = _key()
    if key is None:
        return None
    try:
        mixed = base64.urlsafe_b64decode(stored.encode("ascii"))
    except ValueError:
        return None
    plain = bytes(byte ^ key[index % len(key)] for index, byte in enumerate(mixed))
    try:
        return plain.decode("utf-8")
    except UnicodeDecodeError:
        return None


def last4(plain: str | None) -> str:
    if not plain:
        return ""
    return plain[-4:]


def _key() -> bytes | None:
    secret = get_jwt_secret()
    if not secret:
        return None
    return hashlib.sha256(secret.encode("utf-8")).digest()
