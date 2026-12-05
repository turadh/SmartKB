"""Question answering and the in-app chat stream."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import PlainTextResponse, StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

import app.ai as ai
from app.access import ensure_library
from app.ai import AIError
from app.db import get_db
from app.runtime_config import apply_saved_settings
from app.models.conversation import Conversation, Message, MessageFeedback
from app.models.knowledge_base import KnowledgeBase
from app.models.user import ROLE_ADMIN, User
from app.rate_limit import enforce_rate_limit
from app.retrieval import UNCOVERED_ANSWER, answer_question, build_prompt, retrieve
from app.routers.auth import get_current_user
from app.schemas.knowledge import (
    AskRequest,
    AskResponse,
    ConversationCreate,
    ConversationDetail,
    ConversationPublic,
    ConversationUpdate,
    FeedbackPublic,
    FeedbackWrite,
    MessageCreate,
    MessagePublic,
)

router = APIRouter(tags=["chat"])


@router.post("/ask", response_model=AskResponse)
def ask(
    body: AskRequest,
    db: Session = Depends(get_db),
    user: User = Depends(enforce_rate_limit),
) -> AskResponse:
    ensure_library(db, user, body.knowledge_base_id)
    _library_or_404(db, body.knowledge_base_id)
    apply_saved_settings(db)
    try:
        answer, citations = answer_question(
            db,
            body.knowledge_base_id,
            body.question,
            allow_disabled=user.role == ROLE_ADMIN,
        )
    except AIError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return AskResponse(answer=answer, citations=citations)


@router.post("/conversations", response_model=ConversationPublic, status_code=201)
def create_conversation(
    body: ConversationCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Conversation:
    ensure_library(db, user, body.knowledge_base_id)
    _library_or_404(db, body.knowledge_base_id)
    conversation = Conversation(
        user_id=user.id,
        knowledge_base_id=body.knowledge_base_id,
        title="新对话",
    )
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return conversation


@router.get("/conversations", response_model=list[ConversationPublic])
def list_conversations(
    deleted: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[Conversation]:
    query = select(Conversation).where(Conversation.user_id == user.id)
    if deleted:
        query = query.where(Conversation.deleted_at.is_not(None))
    else:
        query = query.where(Conversation.deleted_at.is_(None))
    return list(
        db.scalars(query.order_by(Conversation.pinned.desc(), Conversation.favorite.desc(), Conversation.id.desc()))
    )


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
def get_conversation(
    conversation_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ConversationDetail:
    conversation = _own_conversation(db, conversation_id, user.id)
    hidden = _library_hidden(db, user, conversation.knowledge_base_id)
    messages = list(
        db.scalars(
            select(Message).where(Message.conversation_id == conversation.id).order_by(Message.id)
        )
    )
    votes = _votes_for(db, user.id, [item.id for item in messages])
    return ConversationDetail(
        id=conversation.id,
        knowledge_base_id=conversation.knowledge_base_id,
        title=conversation.title,
        pinned=conversation.pinned,
        favorite=conversation.favorite,
        created_at=conversation.created_at,
        messages=[
            _public_message(item, votes.get(item.id), hidden)
            for item in messages
        ],
    )


@router.patch("/conversations/{conversation_id}", response_model=ConversationPublic)
def update_conversation(
    conversation_id: int,
    body: ConversationUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Conversation:
    conversation = _own_conversation(db, conversation_id, user.id)
    if body.title is not None:
        conversation.title = body.title
    if body.pinned is not None:
        conversation.pinned = body.pinned
    if body.favorite is not None:
        conversation.favorite = body.favorite
    db.commit()
    db.refresh(conversation)
    return conversation


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(
    conversation_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Response:
    conversation = _own_conversation(db, conversation_id, user.id)
    conversation.deleted_at = datetime.now(timezone.utc)
    db.commit()
    return Response(status_code=204)


@router.post("/conversations/{conversation_id}/restore", response_model=ConversationPublic)
def restore_conversation(
    conversation_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Conversation:
    conversation = db.get(Conversation, conversation_id)
    if conversation is None or conversation.user_id != user.id or conversation.deleted_at is None:
        raise HTTPException(status_code=404, detail="对话不存在")
    conversation.deleted_at = None
    db.commit()
    db.refresh(conversation)
    return conversation


@router.get("/conversations/{conversation_id}/export")
def export_conversation(
    conversation_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> PlainTextResponse:
    conversation = _own_conversation(db, conversation_id, user.id)
    hidden = _library_hidden(db, user, conversation.knowledge_base_id)
    messages = list(
        db.scalars(select(Message).where(Message.conversation_id == conversation.id).order_by(Message.id))
    )
    lines = [f"# {conversation.title}", ""]
    for item in messages:
        content = "这条回答已超出当前知识库权限，导出时已隐藏。" if hidden and item.role == "assistant" else item.content
        lines.append(f"## {item.role}")
        lines.append(content)
        lines.append("")
    return PlainTextResponse("\n".join(lines), media_type="text/markdown; charset=utf-8")


@router.post("/conversations/{conversation_id}/messages")
def post_message(
    conversation_id: int,
    body: MessageCreate,
    db: Session = Depends(get_db),
    user: User = Depends(enforce_rate_limit),
) -> StreamingResponse:
    conversation = _own_conversation(db, conversation_id, user.id)
    ensure_library(db, user, conversation.knowledge_base_id)
    _library_or_404(db, conversation.knowledge_base_id)
    apply_saved_settings(db)
    history = _recent_history(db, conversation.id)
    try:
        citations = retrieve(
            db,
            conversation.knowledge_base_id,
            body.content,
            allow_disabled=user.role == ROLE_ADMIN,
        )
    except AIError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    db.add(Message(conversation_id=conversation.id, role="user", content=body.content))
    if conversation.title == "新对话":
        conversation.title = body.content[:40]
    db.commit()
    return _stream_answer(db, conversation.id, body.content, citations, history)


@router.post("/conversations/{conversation_id}/regenerate")
def regenerate_message(
    conversation_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(enforce_rate_limit),
) -> StreamingResponse:
    conversation = _own_conversation(db, conversation_id, user.id)
    ensure_library(db, user, conversation.knowledge_base_id)
    _library_or_404(db, conversation.knowledge_base_id)
    apply_saved_settings(db)
    messages = list(
        db.scalars(select(Message).where(Message.conversation_id == conversation.id).order_by(Message.id))
    )
    question = next((item.content for item in reversed(messages) if item.role == "user"), None)
    if question is None:
        raise HTTPException(status_code=400, detail="还没有可以重新生成的问题")
    if messages and messages[-1].role == "assistant":
        db.delete(messages[-1])
        db.commit()
    try:
        citations = retrieve(
            db,
            conversation.knowledge_base_id,
            question,
            allow_disabled=user.role == ROLE_ADMIN,
        )
    except AIError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    history = _recent_history(db, conversation.id)
    return _stream_answer(db, conversation.id, question, citations, history)


def _recent_history(db: Session, conversation_id: int) -> list[tuple[str, str]]:
    from app.runtime_config import current_choice

    choice = current_choice()
    turns = choice.context_turns if choice else 3
    if turns <= 0:
        return []
    messages = list(
        db.scalars(select(Message).where(Message.conversation_id == conversation_id).order_by(Message.id))
    )
    window = messages[-(turns * 2) :]
    return [(item.role, item.content) for item in window]


@router.post("/messages/{message_id}/feedback", response_model=FeedbackPublic)
def save_feedback(
    message_id: int,
    body: FeedbackWrite,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> FeedbackPublic:
    message = db.get(Message, message_id)
    if message is None or message.role != "assistant":
        raise HTTPException(status_code=404, detail="回答不存在")
    _own_conversation(db, message.conversation_id, user.id)
    existing = db.scalar(
        select(MessageFeedback).where(
            MessageFeedback.message_id == message.id,
            MessageFeedback.user_id == user.id,
        )
    )
    if existing is None:
        existing = MessageFeedback(message_id=message.id, user_id=user.id, vote=body.vote)
        db.add(existing)
    else:
        existing.vote = body.vote
    existing.reason = body.reason.strip() if body.reason else None
    db.commit()
    return FeedbackPublic(message_id=message.id, vote=body.vote)


def _stream_answer(
    db: Session,
    conversation_id: int,
    question: str,
    citations: list,
    history: list[tuple[str, str]] | None = None,
) -> StreamingResponse:
    prompt = build_prompt(question, citations, history)

    def events():
        apply_saved_settings(db)
        pieces: list[str] = []
        try:
            if not citations:
                pieces.append(UNCOVERED_ANSWER)
                yield _sse({"delta": UNCOVERED_ANSWER})
            else:
                from app.retrieval import cached_answer

                conversation = db.get(Conversation, conversation_id)
                cached = cached_answer(conversation.knowledge_base_id, question) if conversation is not None else None
                if cached:
                    pieces.append(cached)
                    yield _sse({"delta": cached})
                else:
                    for piece in ai.stream_text(prompt):
                        pieces.append(piece)
                        yield _sse({"delta": piece})
        except AIError as exc:
            yield _sse({"error": str(exc)})
            return
        answer = "".join(pieces).strip() or UNCOVERED_ANSWER
        from app.retrieval import store_answer, take_trace
        from app.models.platform import RetrievalTrace

        saved = Message(
            conversation_id=conversation_id,
            role="assistant",
            content=answer,
            citations=citations or None,
        )
        db.add(saved)
        db.commit()
        db.refresh(saved)
        trace = take_trace()
        db.add(
            RetrievalTrace(
                message_id=saved.id,
                rewrite=str(trace.get("rewrite") or "未启用")[:300],
                method=str(trace.get("method") or "未记录")[:32],
                reranker=str(trace.get("reranker") or "未接入")[:80],
                vector_count=int(trace.get("vector_count") or 0),
                keyword_count=int(trace.get("keyword_count") or 0),
                latency_ms=int(trace.get("latency_ms") or 0),
            )
        )
        db.commit()
        if citations:
            conversation = db.get(Conversation, conversation_id)
            if conversation is not None:
                store_answer(conversation.knowledge_base_id, question, answer)
        yield _sse({"done": True, "citations": citations, "message_id": saved.id})

    return StreamingResponse(events(), media_type="text/event-stream")


def _votes_for(db: Session, user_id: int, message_ids: list[int]) -> dict[int, str]:
    if not message_ids:
        return {}
    rows = db.scalars(
        select(MessageFeedback).where(
            MessageFeedback.user_id == user_id,
            MessageFeedback.message_id.in_(message_ids),
        )
    )
    return {row.message_id: row.vote for row in rows}


def _library_or_404(db: Session, knowledge_base_id: int) -> KnowledgeBase:
    library = db.get(KnowledgeBase, knowledge_base_id)
    if library is None:
        raise HTTPException(status_code=404, detail="知识库不存在")
    return library


def _own_conversation(db: Session, conversation_id: int, user_id: int) -> Conversation:
    conversation = db.get(Conversation, conversation_id)
    if conversation is None or conversation.user_id != user_id or conversation.deleted_at is not None:
        raise HTTPException(status_code=404, detail="对话不存在")
    return conversation


def _library_hidden(db: Session, user: User, knowledge_base_id: int) -> bool:
    try:
        ensure_library(db, user, knowledge_base_id)
    except HTTPException:
        return True
    return False


def _public_message(item: Message, vote: str | None, hidden: bool) -> MessagePublic:
    public = MessagePublic.model_validate(item).model_copy(update={"vote": vote})
    if hidden and item.role == "assistant":
        return public.model_copy(update={"content": "这条回答已超出当前知识库权限，内容已隐藏。", "citations": []})
    return public


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
