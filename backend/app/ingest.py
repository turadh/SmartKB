"""Read a stored document, split it, and save vectors."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import delete
from sqlalchemy.orm import Session

import app.ai as ai
from app.ai import AIError
from app.job_state import cancelled as _cancelled
from app.job_state import clear_cancel
from app.models.chunk import Chunk
from app.models.knowledge_base import Document, KnowledgeBase
from collections.abc import Callable

from app.extract import ExtractError, extract_pages
from app.retrieval import bump_retrieval_cache
from app.storage import resolve_upload
from app.text_split import split_text


class IngestError(Exception):
    """The document cannot be indexed. status_code is the HTTP status to return."""

    def __init__(self, message: str, status_code: int) -> None:
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def ingest_document(
    session: Session,
    document: Document,
    on_stage: Callable[[str], None] | None = None,
) -> Document:
    """Replace this version's chunks. Embedding failures leave status ``failed``."""
    library = session.get(KnowledgeBase, document.knowledge_base_id)
    chunk_size = library.chunk_size if library and library.chunk_size else None
    chunk_overlap = library.chunk_overlap if library and library.chunk_overlap else None
    if on_stage is not None:
        on_stage("parsing")
    try:
        target = resolve_upload(document.stored_path)
    except RuntimeError as exc:
        _mark_failed(session, document)
        raise IngestError("文件路径不合法", 400) from exc
    if not target.is_file():
        _mark_failed(session, document)
        raise IngestError("文件不存在，无法入库", 400)
    try:
        pages = extract_pages(target, Path(document.original_filename).suffix.lower())
    except ExtractError as exc:
        _mark_failed(session, document)
        raise IngestError(str(exc), 400) from exc

    pieces: list[tuple[int | None, str]] = []
    for page, text in pages:
        for piece in split_text(text, chunk_size, chunk_overlap):
            pieces.append((page, piece))
    if not pieces:
        _mark_failed(session, document)
        raise IngestError("文件里没有可切分的文本", 400)

    if on_stage is not None:
        on_stage("embedding")
    if _cancelled(document.id):
        _mark_cancelled(session, document)
        raise IngestError("入库已取消", 400)
    try:
        vectors = ai.embed_texts([piece for _page, piece in pieces])
    except AIError as exc:
        _mark_failed(session, document)
        raise IngestError(str(exc), 502) from exc
    if len(vectors) != len(pieces):
        _mark_failed(session, document)
        raise IngestError("向量条数和文本片段不一致", 502)
    try:
        _remember_embedding(session, document.created_by, vectors)
    except IngestError:
        _mark_failed(session, document)
        raise

    session.execute(
        delete(Chunk).where(
            Chunk.document_id == document.id,
            Chunk.version_number == document.version_number,
        )
    )
    for position, ((page, piece), vector) in enumerate(zip(pieces, vectors, strict=True)):
        session.add(
            Chunk(
                document_id=document.id,
                knowledge_base_id=document.knowledge_base_id,
                position=position,
                version_number=document.version_number,
                page=page,
                content=piece,
                embedding=vector,
            )
        )
    document.status = "ready"
    clear_cancel(document.id)
    session.commit()
    session.refresh(document)
    bump_retrieval_cache(document.knowledge_base_id)
    return document


def _remember_embedding(session: Session, user_id: int, vectors: list[list[float]]) -> None:
    if not vectors or not vectors[0]:
        return
    from app.config import get_embedding_model
    from app.settings_store import put_settings, settings_map
    from sqlalchemy import func, select

    from app.models.chunk import Chunk

    values = settings_map(session)
    model = values.get("embedding_model", "").strip() or get_embedding_model()
    fingerprint = f"{model}:{len(vectors[0])}"
    recorded = values.get("embedding_fingerprint", "").strip()
    if recorded and recorded != fingerprint:
        existing = session.scalar(select(func.count()).select_from(Chunk)) or 0
        if existing:
            raise IngestError("Embedding 模型与已有索引不兼容，不能混用。", 400)
    if recorded != fingerprint:
        put_settings(session, {"embedding_fingerprint": fingerprint}, user_id)


def _mark_failed(session: Session, document: Document) -> None:
    document.status = "failed"
    session.commit()


def _mark_cancelled(session: Session, document: Document) -> None:
    document.status = "uploaded"
    session.commit()
