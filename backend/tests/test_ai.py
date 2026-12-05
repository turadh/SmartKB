"""Embedding requests stay OpenAI-compatible, except Volcengine Ark."""

from app.ai import embed_texts


def test_openai_embedding_posts_plain_text(monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "sqlite:///unused.sqlite")
    monkeypatch.setenv("EMBEDDING_BASE_URL", "https://api.openai.com/v1")
    monkeypatch.setenv("EMBEDDING_API_KEY", "test-key")
    monkeypatch.setenv("EMBEDDING_MODEL", "text-embedding-3-small")
    monkeypatch.setenv("EMBEDDING_DIMENSIONS", "4")
    seen: dict = {}

    def fake_post(url: str, api_key: str, payload: dict, label: str) -> dict:
        seen["url"] = url
        seen["api_key"] = api_key
        seen["payload"] = payload
        seen["label"] = label
        return {"data": [{"index": 0, "embedding": [1, 0, 0, 0]}]}

    monkeypatch.setattr("app.ai._post_json", fake_post)

    assert embed_texts(["退款"]) == [[1.0, 0.0, 0.0, 0.0]]
    assert seen["url"] == "https://api.openai.com/v1/embeddings"
    assert seen["payload"] == {"model": "text-embedding-3-small", "input": ["退款"]}


def test_ark_embedding_posts_one_text_per_request(monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "sqlite:///unused.sqlite")
    monkeypatch.setenv("EMBEDDING_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3")
    monkeypatch.setenv("EMBEDDING_API_KEY", "test-key")
    monkeypatch.setenv("EMBEDDING_MODEL", "ep-embedding")
    monkeypatch.setenv("EMBEDDING_DIMENSIONS", "4")
    calls: list[dict] = []

    def fake_post(url: str, api_key: str, payload: dict, label: str) -> dict:
        del api_key, label
        calls.append({"url": url, "payload": payload})
        text = payload["input"][0]["text"]
        vector = [1, 0, 0, 0] if text == "甲" else [0, 1, 0, 0]
        return {"data": {"embedding": vector, "object": "embedding"}}

    monkeypatch.setattr("app.ai._post_json", fake_post)

    vectors = embed_texts(["甲", "乙"])

    assert vectors == [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]]
    assert len(calls) == 2
    assert calls[0]["url"] == "https://ark.cn-beijing.volces.com/api/v3/embeddings/multimodal"
    assert calls[0]["payload"]["input"] == [{"type": "text", "text": "甲"}]
    assert calls[1]["payload"]["input"] == [{"type": "text", "text": "乙"}]
    assert calls[0]["payload"]["dimensions"] == 4
