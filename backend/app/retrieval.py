"""Find the closest ready chunks and ask the model to answer from them."""

from __future__ import annotations

import math
import time
from contextvars import ContextVar

import json

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

import app.ai as ai
from app.config import get_top_k
from app.runtime_config import current_choice
from app.models.chunk import Chunk
from app.models.knowledge_base import Document, KnowledgeBase

UNCOVERED_ANSWER = "知识库中没有覆盖这个问题。"

_cache: dict[tuple, list[dict]] = {}
_generation: dict[int, int] = {}
_trace: ContextVar[dict] = ContextVar("retrieval_trace", default={})


def bump_retrieval_cache(knowledge_base_id: int) -> None:
    """Drop cached hits for one library. Called after ingest or delete."""
    _generation[knowledge_base_id] = _generation.get(knowledge_base_id, 0) + 1
    from app.redis_client import cache_incr

    cache_incr(f"smartkb:gen:{knowledge_base_id}")


def take_trace() -> dict:
    return dict(_trace.get() or {})


def cached_answer(knowledge_base_id: int, question: str) -> str | None:
    choice = current_choice()
    if choice is None or not choice.semantic_cache:
        return None
    from app.redis_client import cache_get

    return cache_get(_answer_key(knowledge_base_id, question))


def store_answer(knowledge_base_id: int, question: str, answer: str) -> None:
    choice = current_choice()
    if choice is None or not choice.semantic_cache or not answer:
        return
    from app.redis_client import cache_set

    cache_set(_answer_key(knowledge_base_id, question), answer, choice.cache_ttl)


def _answer_key(knowledge_base_id: int, question: str) -> str:
    return f"smartkb:answer:{knowledge_base_id}:{_generation.get(knowledge_base_id, 0)}:{question}"


def retrieve(
    session: Session,
    knowledge_base_id: int,
    question: str,
    *,
    allow_disabled: bool = False,
) -> list[dict]:
    """Return the closest citations. No ready chunks means an empty list and no API call."""
    started = time.perf_counter()
    library = session.get(KnowledgeBase, knowledge_base_id)
    if library is None or library.deleted_at is not None or (not library.enabled and not allow_disabled):
        _remember_trace(question, "未启用", 0, 0, "未接入", started)
        return []
    choice = current_choice()
    top_k = library.top_k or (choice.top_k if choice and choice.top_k else get_top_k())
    threshold = _threshold(library, choice)
    ready_exists = session.scalar(
        select(Chunk.id)
        .join(Document, Document.id == Chunk.document_id)
        .where(
            Chunk.knowledge_base_id == knowledge_base_id,
            Document.status == "ready",
            Document.deleted_at.is_(None),
        )
        .limit(1)
    )
    if ready_exists is None:
        _remember_trace(question, "未启用", 0, 0, "未接入", started)
        return []
    search_text, rewrite_note = _rewrite(question, choice)
    cache_key = (
        knowledge_base_id,
        search_text,
        top_k,
        threshold,
        _generation.get(knowledge_base_id, 0),
        allow_disabled,
        rewrite_note,
    )
    cached = _cache.get(cache_key)
    if cached is not None:
        _remember_trace(question, rewrite_note, 0, 0, "未接入", started, method="缓存")
        return [dict(item) for item in cached]

    vector = ai.embed_texts([search_text])[0]
    rows = _ranked_chunks(session, knowledge_base_id, vector, top_k)
    citations: list[dict] = []
    seen: set[int] = set()
    vector_count = 0
    for score, chunk, document in rows:
        if threshold is not None and score < threshold:
            continue
        seen.add(chunk.id)
        vector_count += 1
        citations.append(_citation(chunk, document, score))
    keyword_rows = _keyword_hits(session, knowledge_base_id, search_text, top_k)
    keyword_count = 0
    for score, chunk, document in keyword_rows:
        keyword_count += 1
        if chunk.id in seen:
            continue
        citations.append(_citation(chunk, document, score))
    citations, rerank_note = _rerank(search_text, citations)
    citations = citations[:top_k]
    ttl = choice.cache_ttl if choice else 120
    _cache[cache_key] = [dict(item) for item in citations]
    from app.redis_client import cache_set

    cache_set(f"smartkb:retrieval:{cache_key[0]}:{cache_key[4]}:{search_text}", json.dumps(citations), ttl)
    method = "混合" if vector_count and keyword_count else "向量" if vector_count else "关键词" if keyword_count else "未记录"
    _remember_trace(question, rewrite_note, vector_count, keyword_count, rerank_note, started, method=method)
    return citations


def answer_question(
    session: Session,
    knowledge_base_id: int,
    question: str,
    *,
    allow_disabled: bool = False,
) -> tuple[str, list[dict]]:
    """Answer from citations. An empty search does not call the chat model."""
    citations = retrieve(session, knowledge_base_id, question, allow_disabled=allow_disabled)
    if not citations:
        return UNCOVERED_ANSWER, []
    return ai.complete_text(build_prompt(question, citations)), citations


def build_prompt(question: str, citations: list[dict], history: list[tuple[str, str]] | None = None) -> str:
    blocks = []
    for index, item in enumerate(citations, start=1):
        blocks.append(f"[{index}] {item['filename']}\n{item['text']}")
    context = "\n\n".join(blocks)
    earlier = ""
    if history:
        lines = [f"{role}: {content}" for role, content in history]
        earlier = "最近对话：\n" + "\n".join(lines) + "\n\n"
    return f"{earlier}资料：\n{context}\n\n问题：{question}\n\n请只根据资料回答。资料不够时直接说没有覆盖。"


def _rewrite(question: str, choice) -> tuple[str, str]:
    if choice is None or not choice.rewrite_enabled:
        return question, "未启用"
    try:
        rewritten = ai.complete_text("请把下面的问题改写成一句检索查询，只输出查询本身。\n" + question).strip()
    except ai.AIError as exc:
        return question, f"改写失败：{exc}"[:300]
    line = rewritten.splitlines()[0].strip() if rewritten else ""
    if not line:
        return question, "改写失败：没有返回查询"
    return line[:200], line[:200]


def _rerank(question: str, citations: list[dict]) -> tuple[list[dict], str]:
    if not citations:
        return citations, "未接入"
    try:
        scores = ai.rerank_scores(question, [item["text"] for item in citations])
    except ai.AIError as exc:
        return citations, f"重排失败：{exc}"[:80]
    if scores is None:
        return citations, "未接入"
    paired = sorted(zip(scores, citations, strict=True), key=lambda item: item[0], reverse=True)
    ordered = []
    for score, item in paired:
        copied = dict(item)
        copied["rerank_score"] = round(score, 4)
        ordered.append(copied)
    return ordered, "已重排"


def _remember_trace(
    question: str,
    rewrite: str,
    vector_count: int,
    keyword_count: int,
    reranker: str,
    started: float,
    method: str = "未记录",
) -> None:
    _trace.set(
        {
            "question": question,
            "rewrite": rewrite,
            "method": method,
            "reranker": reranker,
            "vector_count": vector_count,
            "keyword_count": keyword_count,
            "latency_ms": int((time.perf_counter() - started) * 1000),
        }
    )


def _citation(chunk: Chunk, document: Document, score: float) -> dict:
    return {
        "document_id": document.id,
        "chunk_id": chunk.id,
        "filename": document.original_filename,
        "text": chunk.content,
        "score": round(score, 4),
        "page": chunk.page,
    }


def _threshold(library: KnowledgeBase, choice) -> float | None:
    if library.similarity_min:
        try:
            number = float(library.similarity_min)
        except ValueError:
            number = 0
        if number > 0:
            return number
    if choice is not None and choice.similarity_min:
        return choice.similarity_min
    return None


def _version_filter():
    return or_(
        (Document.search_version.is_(None)) & (Chunk.version_number == Document.version_number),
        (Document.search_version.is_not(None)) & (Chunk.version_number == Document.search_version),
    )


def _ranked_chunks(
    session: Session,
    knowledge_base_id: int,
    vector: list[float],
    limit: int,
) -> list[tuple[Chunk, Document]]:
    statement = (
        select(Chunk, Document)
        .join(Document, Document.id == Chunk.document_id)
        .where(
            Chunk.knowledge_base_id == knowledge_base_id,
            Document.status == "ready",
            Document.deleted_at.is_(None),
            _version_filter(),
        )
    )
    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        from sqlalchemy import text

        id_rows = session.execute(
            text(
                """
                SELECT chunks.id
                FROM chunks
                JOIN documents ON documents.id = chunks.document_id
                WHERE chunks.knowledge_base_id = :knowledge_base_id
                  AND documents.status = 'ready'
                  AND documents.deleted_at IS NULL
                  AND (
                    (documents.search_version IS NULL AND chunks.version_number = documents.version_number)
                    OR (documents.search_version IS NOT NULL AND chunks.version_number = documents.search_version)
                  )
                ORDER BY chunks.embedding <=> CAST(:query AS vector)
                LIMIT :limit
                """
            ),
            {
                "knowledge_base_id": knowledge_base_id,
                "query": _vector_literal(vector),
                "limit": limit,
            },
        ).scalars().all()
        ranked: list[tuple[Chunk, Document]] = []
        for chunk_id in id_rows:
            row = session.execute(statement.where(Chunk.id == chunk_id)).one()
            ranked.append((row[0], row[1]))
        return [( _cosine(chunk.embedding, vector), chunk, document) for chunk, document in ranked]

    scored = [
        (_cosine(chunk.embedding, vector), chunk, document)
        for chunk, document in session.execute(statement).all()
    ]
    scored.sort(key=lambda item: item[0], reverse=True)
    return scored[:limit]


def _keyword_hits(
    session: Session,
    knowledge_base_id: int,
    question: str,
    limit: int,
) -> list[tuple[float, Chunk, Document]]:
    needle = question.strip()
    if len(needle) < 2:
        return []
    rows = session.execute(
        select(Chunk, Document)
        .join(Document, Document.id == Chunk.document_id)
        .where(
            Chunk.knowledge_base_id == knowledge_base_id,
            Document.status == "ready",
            Document.deleted_at.is_(None),
            _version_filter(),
            Chunk.content.contains(needle),
        )
        .limit(limit)
    ).all()
    return [(1.0, chunk, document) for chunk, document in rows]


def _vector_literal(vector: list[float]) -> str:
    numbers = []
    for item in vector:
        number = float(item)
        if not math.isfinite(number):
            raise ValueError("向量里有非法数字")
        numbers.append(str(number))
    return "[" + ",".join(numbers) + "]"


def _cosine(left: list[float], right: list[float]) -> float:
    if len(left) != len(right) or not left:
        return -1.0
    dot = 0.0
    left_norm = 0.0
    right_norm = 0.0
    for a, b in zip(left, right, strict=True):
        dot += a * b
        left_norm += a * a
        right_norm += b * b
    if left_norm == 0 or right_norm == 0:
        return -1.0
    return dot / math.sqrt(left_norm * right_norm)
