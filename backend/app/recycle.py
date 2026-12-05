"""Remove recycle-bin rows after the configured number of days.

This runs when an admin opens the recycle bin, and about once an hour in the API process.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.conversation import Conversation
from app.models.knowledge_base import Document, DocumentVersion, KnowledgeBase
from app.settings_store import setting_int, settings_map
from app.storage import delete_upload


def purge_expired(session: Session) -> int:
    days = setting_int(settings_map(session), "recycle_days", 30)
    if days < 1:
        days = 30
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    removed = 0
    documents = list(
        session.scalars(select(Document).where(Document.deleted_at.is_not(None), Document.deleted_at < cutoff))
    )
    for document in documents:
        erase_document_files(session, document)
        session.delete(document)
        removed += 1
    conversations = list(
        session.scalars(
            select(Conversation).where(Conversation.deleted_at.is_not(None), Conversation.deleted_at < cutoff)
        )
    )
    for conversation in conversations:
        session.delete(conversation)
        removed += 1
    libraries = list(
        session.scalars(
            select(KnowledgeBase).where(KnowledgeBase.deleted_at.is_not(None), KnowledgeBase.deleted_at < cutoff)
        )
    )
    for library in libraries:
        paths = list(session.scalars(select(Document.stored_path).where(Document.knowledge_base_id == library.id)))
        paths.extend(
            session.scalars(
                select(DocumentVersion.stored_path)
                .join(Document, Document.id == DocumentVersion.document_id)
                .where(Document.knowledge_base_id == library.id)
            )
        )
        session.delete(library)
        for relative in paths:
            delete_upload(relative)
        removed += 1
    notice_days = setting_int(settings_map(session), "notice_days", 90)
    notice_cutoff = datetime.now(timezone.utc) - timedelta(days=notice_days)
    from app.models.platform import Notification

    old_notices = list(session.scalars(select(Notification).where(Notification.created_at < notice_cutoff)))
    for notice in old_notices:
        session.delete(notice)
        removed += 1
    if removed:
        session.commit()
    return removed


def erase_document_files(session: Session, document: Document) -> None:
    paths = [document.stored_path]
    paths.extend(
        session.scalars(select(DocumentVersion.stored_path).where(DocumentVersion.document_id == document.id))
    )
    for relative in paths:
        delete_upload(relative)