from dataclasses import dataclass
from typing import Any, Dict, List


@dataclass
class TextChunk:
    chunk_index: int
    content: str
    token_count: int
    metadata: Dict[str, Any]


def chunk_text(
    text: str,
    *,
    chunk_size_words: int = 180,
    overlap_words: int = 35,
    base_metadata: Dict[str, Any] | None = None,
) -> List[TextChunk]:
    """Split normalized text into overlapping word-window chunks with metadata."""
    words = text.split()
    if not words:
        return []

    step = max(1, chunk_size_words - overlap_words)
    chunks: List[TextChunk] = []
    idx = 0
    pos = 0
    while pos < len(words):
        window = words[pos : pos + chunk_size_words]
        chunk_str = " ".join(window).strip()
        if chunk_str:
            meta = dict(base_metadata or {})
            meta["chunk_index"] = idx
            meta["word_start"] = pos
            meta["word_end"] = pos + len(window)
            chunks.append(
                TextChunk(
                    chunk_index=idx,
                    content=chunk_str,
                    token_count=int(len(window) * 1.3),
                    metadata=meta,
                )
            )
            idx += 1
        if pos + chunk_size_words >= len(words):
            break
        pos += step
    return chunks
