"""Save and delete uploaded files under the upload root.

The stored name is generated here. Callers must not pass a user-controlled path.
"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from app.config import get_upload_dir


def upload_root() -> Path:
    configured = get_upload_dir()
    if configured:
        root = Path(configured)
    else:
        root = Path(__file__).resolve().parents[2] / "data" / "uploads"
    return root.resolve()


def save_bytes(knowledge_base_id: int, suffix: str, data: bytes) -> str:
    """Write bytes and return a relative path such as ``3/abc.txt``."""
    root = upload_root()
    folder = root / str(knowledge_base_id)
    folder.mkdir(parents=True, exist_ok=True)
    relative = f"{knowledge_base_id}/{uuid4().hex}{suffix}"
    target = resolve_upload(relative)
    target.write_bytes(data)
    return relative


def resolve_upload(relative: str) -> Path:
    """Return the absolute file only when it stays inside the upload root."""
    root = upload_root()
    target = (root / relative).resolve()
    if not target.is_relative_to(root):
        raise RuntimeError("非法文件路径")
    return target


def delete_upload(relative: str) -> None:
    try:
        target = resolve_upload(relative)
    except RuntimeError:
        return
    if target.is_file():
        target.unlink()
