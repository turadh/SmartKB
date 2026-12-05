"""OpenAI-compatible embedding and chat calls.

Tests replace these functions. The running app uses them only when the
matching base URL and API key are both set.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator

import httpx

from app.observe import record_llm

from app.config import (
    POSTGRES_EMBEDDING_DIMENSIONS,
    get_database_url,
    get_embedding_api_key,
    get_embedding_base_url,
    get_embedding_dimensions,
    get_embedding_model,
    get_llm_api_key,
    get_llm_base_url,
    get_llm_model,
)
from app.runtime_config import current_choice

SYSTEM_PROMPT = "你是知答的企业客服。只根据用户给出的资料回答，不要编造资料里没有的事实。"


class AIError(RuntimeError):
    """The cloud API is missing or returned something we cannot use."""


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Turn each text into one vector. The result order matches the input order."""
    base_url = get_embedding_base_url()
    api_key = get_embedding_api_key()
    if not base_url or not api_key:
        raise AIError("未配置 EMBEDDING_BASE_URL 或 EMBEDDING_API_KEY")
    dimension = _expected_dimension()
    started = time.perf_counter()
    vectors: list[list[float]] = []
    # Ark's multimodal endpoint returns one vector per request, not one per input item.
    batch_size = 1 if "volces.com" in base_url else 16
    for start in range(0, len(texts), batch_size):
        batch = texts[start : start + batch_size]
        url, payload = _embedding_request(base_url, batch, dimension)
        body = _post_json(url, api_key, payload, "向量接口")
        vectors.extend(_vectors_from_body(body, len(batch), dimension))
    record_llm(True, int((time.perf_counter() - started) * 1000))
    return vectors


def complete_text(prompt: str) -> str:
    """Ask the chat model for one complete answer."""
    started = time.perf_counter()
    body = _chat(prompt, stream=False)
    try:
        content = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        record_llm(False, int((time.perf_counter() - started) * 1000))
        raise AIError("大模型接口没有返回回答") from exc
    if not isinstance(content, str) or not content.strip():
        record_llm(False, int((time.perf_counter() - started) * 1000))
        raise AIError("大模型接口没有返回回答")
    usage = body.get("usage") if isinstance(body, dict) else None
    tokens = 0
    if isinstance(usage, dict):
        tokens = int(usage.get("total_tokens") or 0)
    record_llm(True, int((time.perf_counter() - started) * 1000), tokens)
    return content.strip()


def stream_text(prompt: str) -> Iterator[str]:
    """Yield answer pieces from a streaming chat completion."""
    base_url, api_key = _llm_settings()
    payload = _chat_payload(prompt, stream=True)
    url = f"{base_url.rstrip('/')}/chat/completions"
    try:
        with httpx.Client(timeout=60) as client:
            with client.stream("POST", url, headers=_headers(api_key), json=payload) as response:
                if response.status_code >= 400:
                    raise AIError(f"大模型接口调用失败（HTTP {response.status_code}）")
                for line in response.iter_lines():
                    piece = _stream_piece(line)
                    if piece is None:
                        continue
                    if piece == "":
                        break
                    yield piece
    except AIError:
        raise
    except httpx.HTTPError as exc:
        raise AIError("大模型接口调用失败") from exc


def _embedding_request(base_url: str, texts: list[str], dimension: int) -> tuple[str, dict]:
    """Build the URL and body for one batch.

    Volcengine Ark's vision embedding model uses /embeddings/multimodal.
    Other OpenAI-compatible servers keep /embeddings.
    """
    choice = current_choice()
    model = (choice.embedding_model if choice and choice.embedding_model else None) or get_embedding_model()
    root = base_url.rstrip("/")
    if "volces.com" in base_url:
        return (
            f"{root}/embeddings/multimodal",
            {
                "model": model,
                "encoding_format": "float",
                "dimensions": dimension,
                "input": [{"type": "text", "text": text} for text in texts],
            },
        )
    return (f"{root}/embeddings", {"model": model, "input": texts})


def _vectors_from_body(body: dict, expected_count: int, dimension: int) -> list[list[float]]:
    rows = _embedding_rows(body)
    if len(rows) != expected_count:
        raise AIError("向量接口返回的条数和文本不一致")
    vectors: list[list[float]] = []
    for item in rows:
        embedding = item.get("embedding") if isinstance(item, dict) else None
        if not isinstance(embedding, list) or len(embedding) != dimension:
            actual = len(embedding) if isinstance(embedding, list) else "未知"
            raise AIError(f"向量维度不一致：期望 {dimension}，实际 {actual}")
        vectors.append([float(number) for number in embedding])
    return vectors


def _embedding_rows(body: dict) -> list:
    data = body.get("data")
    if isinstance(data, dict):
        rows = [data]
    elif isinstance(data, list):
        rows = data
    else:
        raise AIError("向量接口返回的条数和文本不一致")
    if rows and all(isinstance(item, dict) and "index" in item for item in rows):
        return sorted(rows, key=lambda item: item["index"])
    return rows


def _expected_dimension() -> int:
    dimension = get_embedding_dimensions()
    url = get_database_url() or ""
    if url.startswith("postgres") and dimension != POSTGRES_EMBEDDING_DIMENSIONS:
        raise AIError(
            f"PostgreSQL 的向量维度固定为 {POSTGRES_EMBEDDING_DIMENSIONS}，"
            "请把 EMBEDDING_DIMENSIONS 设成这个值。"
        )
    return dimension


def _chat(prompt: str, stream: bool) -> dict:
    base_url, api_key = _llm_settings()
    return _post_json(
        f"{base_url.rstrip('/')}/chat/completions",
        api_key,
        _chat_payload(prompt, stream=stream),
        "大模型接口",
    )


def _chat_payload(prompt: str, stream: bool) -> dict:
    return {
        "model": _chat_model(),
        "temperature": 0,
        "stream": stream,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
    }


def rerank_scores(question: str, passages: list[str]) -> list[float] | None:
    """Ask a configured reranker. None means it is not configured or the body is unusable."""
    choice = current_choice()
    if choice is None or not choice.rerank_base_url or not choice.rerank_api_key or not passages:
        return None
    body = _post_json(
        choice.rerank_base_url.rstrip("/"),
        choice.rerank_api_key,
        {
            "model": choice.rerank_model or "rerank",
            "query": question,
            "documents": passages,
        },
        "重排接口",
    )
    results = body.get("results")
    if not isinstance(results, list) or len(results) != len(passages):
        raise AIError("重排接口没有返回可用分数")
    scores: list[float | None] = [None] * len(passages)
    for item in results:
        if not isinstance(item, dict):
            raise AIError("重排接口没有返回可用分数")
        try:
            index = int(item["index"])
            scores[index] = float(item["relevance_score"])
        except (KeyError, TypeError, ValueError, IndexError) as exc:
            raise AIError("重排接口没有返回可用分数") from exc
    if any(score is None for score in scores):
        raise AIError("重排接口没有返回可用分数")
    return [float(score) for score in scores if score is not None]


def _chat_model() -> str:
    choice = current_choice()
    return (choice.model if choice and choice.model else None) or get_llm_model()


def _llm_settings() -> tuple[str, str]:
    choice = current_choice()
    base_url = (choice.base_url if choice else None) or get_llm_base_url()
    api_key = (choice.api_key if choice else None) or get_llm_api_key()
    if not base_url or not api_key:
        raise AIError("未配置 LLM_BASE_URL 或 LLM_API_KEY")
    return base_url, api_key


def _headers(api_key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}


def _post_json(url: str, api_key: str, payload: dict, label: str) -> dict:
    try:
        response = httpx.post(url, headers=_headers(api_key), json=payload, timeout=60)
    except httpx.HTTPError as exc:
        raise AIError(f"{label}调用失败") from exc
    if response.status_code >= 400:
        raise AIError(f"{label}调用失败（HTTP {response.status_code}）")
    try:
        body = response.json()
    except ValueError as exc:
        raise AIError(f"{label}返回的不是 JSON") from exc
    if not isinstance(body, dict):
        raise AIError(f"{label}返回的不是 JSON 对象")
    return body


def _stream_piece(line: str) -> str | None:
    """Return a text piece, '' when the stream is done, or None to skip the line."""
    if not line or not line.startswith("data:"):
        return None
    payload = line.removeprefix("data:").strip()
    if payload == "[DONE]":
        return ""
    try:
        body = json.loads(payload)
        delta = body["choices"][0].get("delta") or {}
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise AIError("大模型流式响应无法解析") from exc
    content = delta.get("content")
    if not content:
        return None
    if not isinstance(content, str):
        raise AIError("大模型流式响应无法解析")
    return content
