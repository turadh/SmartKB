"""Request and response bodies for knowledge bases, documents, and answers."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class KnowledgeBaseWrite(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        name = value.strip()
        if not name or len(name) > 100:
            raise ValueError("名称长度需要在 1 到 100 之间")
        return name

    @field_validator("description")
    @classmethod
    def empty_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        text = value.strip()
        return text or None


class KnowledgeBasePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None
    enabled: bool = True
    created_by: int
    created_at: datetime
    updated_at: datetime


class DocumentPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    knowledge_base_id: int
    original_filename: str
    size_bytes: int
    status: str
    category_id: int | None = None
    version_number: int = 1
    tag_ids: list[int] = Field(default_factory=list)
    created_by: int
    created_at: datetime


class Citation(BaseModel):
    document_id: int
    chunk_id: int
    filename: str
    text: str
    score: float | None = None
    page: int | None = None


class AskRequest(BaseModel):
    knowledge_base_id: int
    question: str = Field(min_length=1, max_length=2000)

    @field_validator("question")
    @classmethod
    def strip_question(cls, value: str) -> str:
        question = value.strip()
        if not question:
            raise ValueError("问题不能为空")
        return question


class AskResponse(BaseModel):
    answer: str
    citations: list[Citation]


class ConversationCreate(BaseModel):
    knowledge_base_id: int


class ConversationPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    knowledge_base_id: int
    title: str
    pinned: bool = False
    favorite: bool = False
    created_at: datetime


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=2000)

    @field_validator("content")
    @classmethod
    def strip_content(cls, value: str) -> str:
        content = value.strip()
        if not content:
            raise ValueError("消息不能为空")
        return content


class MessagePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: str
    content: str
    citations: list[Citation] | None = None
    vote: str | None = None
    created_at: datetime


class FeedbackWrite(BaseModel):
    vote: str = Field(pattern="^(up|down)$")
    reason: str | None = Field(default=None, max_length=500)


class FeedbackPublic(BaseModel):
    message_id: int
    vote: str


class ConversationUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=80)
    pinned: bool | None = None
    favorite: bool | None = None

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        title = value.strip()
        if not title:
            raise ValueError("标题不能为空")
        return title[:80]


class ConversationDetail(ConversationPublic):
    messages: list[MessagePublic]


class EnabledWrite(BaseModel):
    enabled: bool


class NameWrite(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    parent_id: int | None = None

    @field_validator("name")
    @classmethod
    def strip_label(cls, value: str) -> str:
        name = value.strip()
        if not name:
            raise ValueError("名称不能为空")
        return name[:80]


class DocumentMeta(BaseModel):
    category_id: int | None = None
    tag_ids: list[int] = Field(default_factory=list)
