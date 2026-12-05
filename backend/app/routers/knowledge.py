"""Knowledge base and document routes. Writing requires an admin."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field
from fastapi.responses import FileResponse
from sqlalchemy import delete as sql_delete
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.access import ensure_download, ensure_library, ensure_library_writer
from app.audit import record
from app.config import get_max_upload_bytes
from app.db import get_db
from app.deps import get_current_admin
from app.extract import ExtractError, extract_pages
from app.ingest import IngestError
from app.jobs import enqueue
from app.models.chunk import Chunk
from app.models.knowledge_base import Category, Document, DocumentTag, DocumentVersion, KnowledgeBase, Tag
from app.models.platform import KnowledgeGrant
from app.models.user import ROLE_ADMIN, ROLE_KB_ADMIN, User
from app.recycle import purge_expired
from app.routers.auth import get_current_user
from app.schemas.knowledge import (
    DocumentMeta,
    DocumentPublic,
    EnabledWrite,
    KnowledgeBasePublic,
    KnowledgeBaseWrite,
    NameWrite,
)
from app.settings_store import setting_int, settings_map
from app.storage import delete_upload, resolve_upload, save_bytes

router = APIRouter(tags=["knowledge"])

ALLOWED_SUFFIXES = {".txt", ".md", ".csv", ".pdf", ".docx", ".xlsx", ".pptx"}


@router.post("/knowledge-bases", response_model=KnowledgeBasePublic, status_code=201)
def create_knowledge_base(
    body: KnowledgeBaseWrite,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_admin),
) -> KnowledgeBase:
    library = KnowledgeBase(name=body.name, description=body.description, created_by=user.id)
    db.add(library)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="知识库名称已存在") from None
    db.refresh(library)
    return library


@router.get("/knowledge-bases", response_model=list[KnowledgeBasePublic])
def list_knowledge_bases(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[KnowledgeBase]:
    query = select(KnowledgeBase).where(KnowledgeBase.deleted_at.is_(None)).order_by(KnowledgeBase.id.desc())
    if user.role not in {ROLE_ADMIN, ROLE_KB_ADMIN}:
        query = query.where(KnowledgeBase.enabled.is_(True))
    if user.role != ROLE_ADMIN and user.access_limited:
        allowed = select(KnowledgeGrant.knowledge_base_id).where(KnowledgeGrant.user_id == user.id)
        query = query.where(KnowledgeBase.id.in_(allowed))
    return list(db.scalars(query))


@router.get("/knowledge-bases/{knowledge_base_id}", response_model=KnowledgeBasePublic)
def get_knowledge_base(
    knowledge_base_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> KnowledgeBase:
    ensure_library(db, user, knowledge_base_id)
    return _library_or_404(db, knowledge_base_id)


@router.patch("/knowledge-bases/{knowledge_base_id}", response_model=KnowledgeBasePublic)
def update_knowledge_base(
    knowledge_base_id: int,
    body: KnowledgeBaseWrite,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> KnowledgeBase:
    ensure_library_writer(db, user, knowledge_base_id)
    library = _library_or_404(db, knowledge_base_id)
    library.name = body.name
    library.description = body.description
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="知识库名称已存在") from None
    db.refresh(library)
    return library


@router.delete("/knowledge-bases/{knowledge_base_id}", status_code=204)
def delete_knowledge_base(
    knowledge_base_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_admin),
) -> Response:
    library = db.get(KnowledgeBase, knowledge_base_id)
    if library is None or library.deleted_at is not None:
        raise HTTPException(status_code=404, detail="知识库不存在")
    library.deleted_at = datetime.now(timezone.utc)
    db.commit()
    return Response(status_code=204)


@router.get("/knowledge-bases/{knowledge_base_id}/impact")
def library_impact(
    knowledge_base_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    ensure_library_writer(db, user, knowledge_base_id)
    library = _library_or_404(db, knowledge_base_id)
    documents = db.scalar(select(func.count()).select_from(Document).where(Document.knowledge_base_id == library.id, Document.deleted_at.is_(None))) or 0
    versions = db.scalar(
        select(func.count())
        .select_from(DocumentVersion)
        .join(Document, Document.id == DocumentVersion.document_id)
        .where(Document.knowledge_base_id == library.id)
    ) or 0
    chunks = db.scalar(select(func.count()).select_from(Chunk).where(Chunk.knowledge_base_id == library.id)) or 0
    return {"documents": documents, "versions": versions, "chunks": chunks}


@router.delete("/knowledge-bases/{knowledge_base_id}/permanent", status_code=204)
def purge_knowledge_base(
    knowledge_base_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_admin),
) -> Response:
    library = db.get(KnowledgeBase, knowledge_base_id)
    if library is None or library.deleted_at is None:
        raise HTTPException(status_code=404, detail="知识库不存在")
    paths = list(db.scalars(select(Document.stored_path).where(Document.knowledge_base_id == library.id)))
    paths.extend(
        db.scalars(
            select(DocumentVersion.stored_path)
            .join(Document, Document.id == DocumentVersion.document_id)
            .where(Document.knowledge_base_id == library.id)
        )
    )
    db.delete(library)
    db.commit()
    for relative in paths:
        delete_upload(relative)
    return Response(status_code=204)


@router.post("/knowledge-bases/{knowledge_base_id}/restore", response_model=KnowledgeBasePublic)
def restore_knowledge_base(
    knowledge_base_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_admin),
) -> KnowledgeBase:
    library = db.get(KnowledgeBase, knowledge_base_id)
    if library is None or library.deleted_at is None:
        raise HTTPException(status_code=404, detail="知识库不存在")
    library.deleted_at = None
    db.commit()
    db.refresh(library)
    return library


@router.get("/knowledge-bases/{knowledge_base_id}/documents", response_model=list[DocumentPublic])
def list_documents(
    knowledge_base_id: int,
    category_id: int | None = None,
    tag_id: int | None = None,
    q: str = "",
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[Document]:
    ensure_library(db, user, knowledge_base_id)
    _library_or_404(db, knowledge_base_id)
    query = select(Document).where(
        Document.knowledge_base_id == knowledge_base_id,
        Document.deleted_at.is_(None),
    )
    if category_id is not None:
        query = query.where(Document.category_id == category_id)
    if tag_id is not None:
        query = query.where(Document.id.in_(select(DocumentTag.document_id).where(DocumentTag.tag_id == tag_id)))
    if q.strip():
        query = query.where(Document.original_filename.contains(q.strip()))
    rows = list(db.scalars(query.order_by(Document.id.desc())))
    _attach_tags(db, rows)
    return rows


@router.post(
    "/knowledge-bases/{knowledge_base_id}/documents",
    response_model=DocumentPublic,
    status_code=201,
)
def upload_document(
    knowledge_base_id: int,
    file: UploadFile = File(...),
    on_duplicate: str = Query(default="ask"),
    category_id: int | None = Form(default=None),
    tag_ids: str = Form(default=""),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Document:
    ensure_library_writer(db, user, knowledge_base_id)
    library = _library_or_404(db, knowledge_base_id)
    original, suffix = _checked_name(file.filename, db)
    limit = setting_int(settings_map(db), "max_upload_bytes", 0) or get_max_upload_bytes()
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status_code=400, detail="文件超过大小限制")
    if len(data) == 0:
        raise HTTPException(status_code=400, detail="文件是空的")
    digest = hashlib.sha256(data).hexdigest()
    existing = db.scalar(
        select(Document).where(
            Document.knowledge_base_id == library.id,
            Document.content_hash == digest,
            Document.deleted_at.is_(None),
        )
    )
    if existing is not None:
        return _take_duplicate(db, existing, original, suffix, data, digest, on_duplicate)
    relative = save_bytes(library.id, suffix, data)
    document = Document(
        knowledge_base_id=library.id,
        original_filename=original,
        stored_path=relative,
        size_bytes=len(data),
        content_hash=digest,
        status="uploaded",
        created_by=user.id,
    )
    db.add(document)
    try:
        db.commit()
    except Exception:
        db.rollback()
        delete_upload(relative)
        raise
    db.refresh(document)
    _apply_labels(db, document, category_id, tag_ids)
    return document


@router.get("/documents/{document_id}", response_model=DocumentPublic)
def get_document(
    document_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Document:
    document = _document_or_404(db, document_id)
    ensure_library(db, user, document.knowledge_base_id)
    _attach_tags(db, [document])
    return document


@router.get("/documents/{document_id}/file")
def download_document(
    document_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> FileResponse:
    document = _document_or_404(db, document_id)
    ensure_download(db, user, document.knowledge_base_id)
    try:
        target = resolve_upload(document.stored_path)
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail="文件路径不合法") from exc
    if not target.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")
    record(
        db,
        actor_id=user.id,
        action="download",
        object_type="document",
        object_id=str(document.id),
        summary=f"下载 {document.original_filename}",
        ip=request.client.host if request.client else None,
    )
    db.commit()
    return FileResponse(target, filename=_header_filename(document.original_filename))


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(
    document_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Response:
    document = _document_or_404(db, document_id)
    ensure_library_writer(db, user, document.knowledge_base_id)
    if document.deleted_at is not None:
        raise HTTPException(status_code=404, detail="文档不存在")
    document.deleted_at = datetime.now(timezone.utc)
    document.status = "uploaded"
    db.execute(sql_delete(Chunk).where(Chunk.document_id == document.id))
    from app.retrieval import bump_retrieval_cache

    bump_retrieval_cache(document.knowledge_base_id)
    db.commit()
    return Response(status_code=204)


@router.post("/documents/{document_id}/ingest", response_model=DocumentPublic)
def ingest(
    document_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Document:
    document = _document_or_404(db, document_id)
    ensure_library_writer(db, user, document.knowledge_base_id)
    job = enqueue(db, document)
    db.refresh(document)
    if job.stage == "failed":
        code = 502 if job.detail and ("向量" in job.detail or "大模型" in job.detail) else 400
        raise HTTPException(status_code=code, detail=job.detail or "入库失败")
    return document


def _library_or_404(db: Session, knowledge_base_id: int) -> KnowledgeBase:
    library = db.get(KnowledgeBase, knowledge_base_id)
    if library is None or library.deleted_at is not None:
        raise HTTPException(status_code=404, detail="知识库不存在")
    return library


def _apply_labels(db: Session, document: Document, category_id: int | None, tag_ids: str) -> None:
    if category_id:
        category = db.get(Category, category_id)
        if category is None or category.knowledge_base_id != document.knowledge_base_id:
            raise HTTPException(status_code=400, detail="分类不属于这个知识库")
        document.category_id = category_id
    ids = [int(part) for part in tag_ids.split(",") if part.strip().isdigit()]
    for tag_id in ids:
        tag = db.get(Tag, tag_id)
        if tag is None or tag.knowledge_base_id != document.knowledge_base_id:
            raise HTTPException(status_code=400, detail="标签不属于这个知识库")
        exists = db.scalar(
            select(DocumentTag).where(DocumentTag.document_id == document.id, DocumentTag.tag_id == tag.id)
        )
        if exists is None:
            db.add(DocumentTag(document_id=document.id, tag_id=tag.id))
    if category_id or ids:
        db.commit()
    _attach_tags(db, [document])


def _attach_tags(db: Session, documents: list[Document]) -> None:
    if not documents:
        return
    ids = [item.id for item in documents]
    links = db.execute(select(DocumentTag.document_id, DocumentTag.tag_id).where(DocumentTag.document_id.in_(ids))).all()
    grouped: dict[int, list[int]] = {item.id: [] for item in documents}
    for document_id, tag_id in links:
        grouped.setdefault(document_id, []).append(tag_id)
    for item in documents:
        item.tag_ids = grouped.get(item.id, [])


def _document_or_404(db: Session, document_id: int) -> Document:
    document = db.get(Document, document_id)
    if document is None or document.deleted_at is not None:
        raise HTTPException(status_code=404, detail="文档不存在")
    return document


def _take_duplicate(
    db: Session,
    existing: Document,
    original: str,
    suffix: str,
    data: bytes,
    digest: str,
    on_duplicate: str,
) -> Document:
    if on_duplicate == "skip":
        return existing
    if on_duplicate == "ask":
        raise HTTPException(status_code=409, detail=f"文件内容已存在（文档 {existing.id}）")
    if on_duplicate not in {"overwrite", "version"}:
        raise HTTPException(status_code=400, detail="重复文件的处理方式不正确")
    if on_duplicate == "version":
        db.add(
            DocumentVersion(
                document_id=existing.id,
                version_number=existing.version_number,
                stored_path=existing.stored_path,
                size_bytes=existing.size_bytes,
                content_hash=existing.content_hash,
            )
        )
        existing.version_number += 1
    else:
        delete_upload(existing.stored_path)
    relative = save_bytes(existing.knowledge_base_id, suffix, data)
    existing.stored_path = relative
    existing.original_filename = original
    existing.size_bytes = len(data)
    existing.content_hash = digest
    existing.status = "uploaded"
    db.execute(sql_delete(Chunk).where(Chunk.document_id == existing.id))
    try:
        db.commit()
    except Exception:
        db.rollback()
        delete_upload(relative)
        raise
    db.refresh(existing)
    return existing


def _allowed_suffixes(db: Session | None) -> set[str]:
    if db is None:
        return ALLOWED_SUFFIXES
    raw = settings_map(db).get("allowed_suffixes", "")
    if not raw.strip():
        return ALLOWED_SUFFIXES
    found = set()
    for item in raw.split(","):
        text = item.strip().lower()
        if not text:
            continue
        found.add(text if text.startswith(".") else f".{text}")
    return found or ALLOWED_SUFFIXES


def _checked_name(filename: str | None, db: Session | None = None) -> tuple[str, str]:
    if not filename or not filename.strip():
        raise HTTPException(status_code=400, detail="请选择文件")
    base = Path(filename).name.strip()
    if not base or base in {".", ".."} or "/" in base or "\\" in base:
        raise HTTPException(status_code=400, detail="文件名不合法")
    if len(base) > 255:
        raise HTTPException(status_code=400, detail="文件名过长")
    suffix = Path(base).suffix.lower()
    allowed = _allowed_suffixes(db)
    if suffix not in allowed:
        raise HTTPException(
            status_code=400,
            detail="只支持 .txt、.md、.csv、.pdf、.docx、.xlsx 和 .pptx",
        )
    return base, suffix


def _header_filename(filename: str) -> str:
    return filename.replace("\r", "").replace("\n", "").replace('"', "")


@router.patch("/knowledge-bases/{knowledge_base_id}/enabled", response_model=KnowledgeBasePublic)
def set_enabled(
    knowledge_base_id: int,
    body: EnabledWrite,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> KnowledgeBase:
    ensure_library_writer(db, user, knowledge_base_id)
    library = _library_or_404(db, knowledge_base_id)
    library.enabled = body.enabled
    db.commit()
    db.refresh(library)
    return library


@router.get("/knowledge-bases/{knowledge_base_id}/categories")
def list_categories(
    knowledge_base_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[dict]:
    ensure_library(db, user, knowledge_base_id)
    rows = db.scalars(select(Category).where(Category.knowledge_base_id == knowledge_base_id).order_by(Category.id))
    return [{"id": row.id, "name": row.name, "parent_id": row.parent_id} for row in rows]


@router.post("/knowledge-bases/{knowledge_base_id}/categories", status_code=201)
def create_category(
    knowledge_base_id: int,
    body: NameWrite,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    ensure_library_writer(db, user, knowledge_base_id)
    _library_or_404(db, knowledge_base_id)
    if body.parent_id is not None:
        parent = db.get(Category, body.parent_id)
        if parent is None or parent.knowledge_base_id != knowledge_base_id:
            raise HTTPException(status_code=400, detail="上级分类不存在")
    row = Category(knowledge_base_id=knowledge_base_id, name=body.name, parent_id=body.parent_id)
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="分类名称已存在") from None
    db.refresh(row)
    return {"id": row.id, "name": row.name, "parent_id": row.parent_id}


@router.get("/knowledge-bases/{knowledge_base_id}/tags")
def list_tags(
    knowledge_base_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[dict]:
    ensure_library(db, user, knowledge_base_id)
    rows = db.scalars(select(Tag).where(Tag.knowledge_base_id == knowledge_base_id).order_by(Tag.id))
    return [{"id": row.id, "name": row.name} for row in rows]


@router.post("/knowledge-bases/{knowledge_base_id}/tags", status_code=201)
def create_tag(
    knowledge_base_id: int,
    body: NameWrite,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    ensure_library_writer(db, user, knowledge_base_id)
    _library_or_404(db, knowledge_base_id)
    row = Tag(knowledge_base_id=knowledge_base_id, name=body.name[:40])
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="标签名称已存在") from None
    db.refresh(row)
    return {"id": row.id, "name": row.name}


@router.patch("/documents/{document_id}/meta", response_model=DocumentPublic)
def update_document_meta(
    document_id: int,
    body: DocumentMeta,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Document:
    document = _document_or_404(db, document_id)
    ensure_library_writer(db, user, document.knowledge_base_id)
    if body.category_id is not None:
        category = db.get(Category, body.category_id)
        if category is None or category.knowledge_base_id != document.knowledge_base_id:
            raise HTTPException(status_code=400, detail="分类不属于这个知识库")
    document.category_id = body.category_id
    db.execute(sql_delete(DocumentTag).where(DocumentTag.document_id == document.id))
    for tag_id in body.tag_ids:
        tag = db.get(Tag, tag_id)
        if tag is None or tag.knowledge_base_id != document.knowledge_base_id:
            raise HTTPException(status_code=400, detail="标签不属于这个知识库")
        db.add(DocumentTag(document_id=document.id, tag_id=tag.id))
    db.commit()
    db.refresh(document)
    _attach_tags(db, [document])
    return document


@router.get("/documents/{document_id}/preview")
def preview_document(
    document_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    document = _document_or_404(db, document_id)
    ensure_library(db, user, document.knowledge_base_id)
    try:
        target = resolve_upload(document.stored_path)
        suffix = Path(document.original_filename).suffix.lower()
        pages = extract_pages(target, suffix)
    except (RuntimeError, ExtractError) as exc:
        raise HTTPException(status_code=400, detail=str(exc) or "无法预览") from exc
    text = "\n\n".join(part for _page, part in pages)
    return {
        "text": text[:8000],
        "kind": suffix,
        "pages": [{"page": page, "text": part[:2000]} for page, part in pages[:30]],
    }


@router.get("/documents/{document_id}/versions")
def list_versions(
    document_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[dict]:
    document = _document_or_404(db, document_id)
    ensure_library(db, user, document.knowledge_base_id)
    history = db.scalars(
        select(DocumentVersion).where(DocumentVersion.document_id == document.id).order_by(DocumentVersion.id)
    )
    rows = [
        {
            "version_number": item.version_number,
            "size_bytes": item.size_bytes,
            "current": False,
        }
        for item in history
    ]
    rows.append(
        {
            "version_number": document.version_number,
            "size_bytes": document.size_bytes,
            "current": True,
        }
    )
    return rows


@router.get("/admin/recycle")
def list_recycle(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    if user.role not in {ROLE_ADMIN, ROLE_KB_ADMIN}:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    removed = purge_expired(db)
    documents = list(db.scalars(select(Document).where(Document.deleted_at.is_not(None)).order_by(Document.id.desc())))
    libraries = list(db.scalars(select(KnowledgeBase).where(KnowledgeBase.deleted_at.is_not(None)).order_by(KnowledgeBase.id.desc())))
    return {
        "purged": removed,
        "libraries": [
            {"id": item.id, "name": item.name, "deleted_at": item.deleted_at}
            for item in libraries
        ],
        "documents": [
            {
                "id": item.id,
                "knowledge_base_id": item.knowledge_base_id,
                "original_filename": item.original_filename,
                "deleted_at": item.deleted_at,
            }
            for item in documents
        ],
    }


@router.post("/documents/{document_id}/restore", response_model=DocumentPublic)
def restore_document(
    document_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Document:
    document = db.get(Document, document_id)
    if document is None or document.deleted_at is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    ensure_library_writer(db, user, document.knowledge_base_id)
    document.deleted_at = None
    document.status = "uploaded"
    db.commit()
    db.refresh(document)
    return document


@router.delete("/documents/{document_id}/permanent", status_code=204)
def purge_document(
    document_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Response:
    document = db.get(Document, document_id)
    if document is None or document.deleted_at is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    ensure_library_writer(db, user, document.knowledge_base_id)
    from app.recycle import erase_document_files

    erase_document_files(db, document)
    db.delete(document)
    db.commit()
    return Response(status_code=204)


class BatchWrite(BaseModel):
    document_ids: list[int] = Field(min_length=1, max_length=50)
    action: str = Field(pattern="^(delete|ingest|labels)$")
    category_id: int | None = None
    tag_ids: list[int] = Field(default_factory=list)


@router.post("/documents/batch")
def batch_documents(
    body: BatchWrite,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    done = 0
    for document_id in body.document_ids:
        document = _document_or_404(db, document_id)
        ensure_library_writer(db, user, document.knowledge_base_id)
        if body.action == "delete":
            document.deleted_at = datetime.now(timezone.utc)
            document.status = "uploaded"
            db.execute(sql_delete(Chunk).where(Chunk.document_id == document.id))
            from app.retrieval import bump_retrieval_cache

            bump_retrieval_cache(document.knowledge_base_id)
        elif body.action == "labels":
            update_document_meta(document.id, DocumentMeta(category_id=body.category_id, tag_ids=body.tag_ids), db, user)
        else:
            enqueue(db, document)
        done += 1
    db.commit()
    return {"ok": True, "count": done}


@router.post("/documents/{document_id}/cancel")
def cancel_ingest(
    document_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    document = _document_or_404(db, document_id)
    ensure_library_writer(db, user, document.knowledge_base_id)
    from app.job_state import request_cancel
    from app.models.platform import IndexJob

    request_cancel(document.id)
    job = db.scalar(select(IndexJob).where(IndexJob.document_id == document.id).order_by(IndexJob.id.desc()))
    if job is not None and job.stage == "queued":
        job.stage = "cancelled"
        job.detail = "入库已取消"
        document.status = "uploaded"
        db.commit()
    return {"ok": True}


@router.post("/knowledge-bases/{knowledge_base_id}/rollback")
def rollback_index(
    knowledge_base_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """Point search at the previous indexed version when those chunks still exist."""
    ensure_library_writer(db, user, knowledge_base_id)
    documents = list(
        db.scalars(
            select(Document).where(
                Document.knowledge_base_id == knowledge_base_id,
                Document.deleted_at.is_(None),
                Document.version_number > 1,
            )
        )
    )
    changed = 0
    for document in documents:
        previous = document.version_number - 1
        count = db.scalar(
            select(func.count()).select_from(Chunk).where(
                Chunk.document_id == document.id,
                Chunk.version_number == previous,
            )
        ) or 0
        if count == 0:
            continue
        document.search_version = previous
        changed += 1
    if changed == 0:
        raise HTTPException(status_code=400, detail="没有可回滚的索引版本")
    from app.retrieval import bump_retrieval_cache

    bump_retrieval_cache(knowledge_base_id)
    record(
        db,
        actor_id=user.id,
        action="index_rollback",
        object_type="knowledge_base",
        object_id=str(knowledge_base_id),
        summary=f"回滚了 {changed} 份文档的检索版本",
        ip=request.client.host if request.client else None,
    )
    db.commit()
    return {"ok": True, "count": changed}


@router.post("/documents/{document_id}/versions/{version_number}/search")
def use_version_for_search(
    document_id: int,
    version_number: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    document = _document_or_404(db, document_id)
    ensure_library_writer(db, user, document.knowledge_base_id)
    count = db.scalar(
        select(func.count()).select_from(Chunk).where(
            Chunk.document_id == document.id,
            Chunk.version_number == version_number,
        )
    ) or 0
    if count == 0:
        raise HTTPException(status_code=400, detail="这个版本还没有向量，不能拿来检索")
    document.search_version = None if version_number == document.version_number else version_number
    from app.retrieval import bump_retrieval_cache

    bump_retrieval_cache(document.knowledge_base_id)
    db.commit()
    return {"ok": True, "search_version": document.search_version or document.version_number}


@router.delete("/documents/{document_id}/versions/{version_number}", status_code=204)
def delete_version(
    document_id: int,
    version_number: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Response:
    document = _document_or_404(db, document_id)
    ensure_library_writer(db, user, document.knowledge_base_id)
    if version_number == document.version_number:
        raise HTTPException(status_code=400, detail="删除当前版本请删除整份文档，或先切换检索版本")
    version = db.scalar(
        select(DocumentVersion).where(
            DocumentVersion.document_id == document.id,
            DocumentVersion.version_number == version_number,
        )
    )
    if version is None:
        raise HTTPException(status_code=404, detail="版本不存在")
    delete_upload(version.stored_path)
    db.execute(sql_delete(Chunk).where(Chunk.document_id == document.id, Chunk.version_number == version_number))
    db.delete(version)
    if document.search_version == version_number:
        document.search_version = None
    db.commit()
    return Response(status_code=204)
