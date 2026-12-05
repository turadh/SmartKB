"""Create the first admin user. Run by hand; it is not called on API startup.

From the backend directory:

    python -m app.bootstrap_admin

Reads ADMIN_EMAIL and ADMIN_PASSWORD from the environment. The password is
hashed and never printed.
"""

from __future__ import annotations

import os
import sys

from sqlalchemy import select

from app.db import DatabaseNotConfiguredError, get_session_factory
from app.models.user import ROLE_ADMIN, User
from app.security import hash_password


class AdminBootstrapError(RuntimeError):
    """Raised when an admin user must not be created."""


def create_admin() -> str:
    """Insert one new admin and return the stored email."""
    email = os.getenv("ADMIN_EMAIL", "").strip().lower()
    password = os.getenv("ADMIN_PASSWORD", "")
    if not email or not password.strip():
        raise AdminBootstrapError("ADMIN_EMAIL and ADMIN_PASSWORD are required.")

    try:
        factory = get_session_factory()
    except DatabaseNotConfiguredError as exc:
        raise AdminBootstrapError(str(exc)) from exc

    session = factory()
    try:
        existing_admin = session.scalar(select(User).where(User.role == ROLE_ADMIN).limit(1))
        if existing_admin is not None:
            raise AdminBootstrapError("An admin user already exists.")
        taken = session.scalar(select(User).where(User.email == email))
        if taken is not None:
            raise AdminBootstrapError("That email is already registered.")
        session.add(User(email=email, password_hash=hash_password(password), role=ROLE_ADMIN))
        session.commit()
    except AdminBootstrapError:
        session.rollback()
        raise
    finally:
        session.close()
    return email


def main() -> None:
    try:
        email = create_admin()
    except AdminBootstrapError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from exc
    print(f"Created admin user {email}.")


if __name__ == "__main__":
    main()
