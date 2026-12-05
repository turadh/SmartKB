"""Split document text into overlapping pieces before embedding."""

from __future__ import annotations

CHUNK_SIZE = 400
CHUNK_OVERLAP = 50


def split_text(text: str, chunk_size: int | None = None, chunk_overlap: int | None = None) -> list[str]:
    """Return ordered pieces. Empty text returns an empty list."""
    size = chunk_size if chunk_size and chunk_size > 0 else CHUNK_SIZE
    overlap = chunk_overlap if chunk_overlap is not None and chunk_overlap >= 0 else CHUNK_OVERLAP
    if overlap >= size:
        overlap = max(0, size // 5)
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not cleaned:
        return []
    pieces: list[str] = []
    start = 0
    while start < len(cleaned):
        end = min(start + size, len(cleaned))
        pieces.append(cleaned[start:end])
        if end >= len(cleaned):
            break
        start = end - overlap
    return pieces
