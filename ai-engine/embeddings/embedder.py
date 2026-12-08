from typing import List, Optional
import hashlib
import math
from config import get_ai_settings

_model_instance = None
_model_load_error: Optional[str] = None


def _get_sentence_transformer():
    global _model_instance, _model_load_error
    if _model_instance is not None:
        return _model_instance
    if _model_load_error is not None:
        return None
    settings = get_ai_settings()
    try:
        from sentence_transformers import SentenceTransformer

        _model_instance = SentenceTransformer(
            settings.embedding_model_name,
            local_files_only=settings.hf_hub_offline,
        )
        return _model_instance
    except Exception as exc:
        _model_load_error = str(exc)
        return None


def deterministic_fallback_embedding(text: str, dim: int = 384) -> List[float]:
    """Deterministic unit-normalized feature hash embedding used only when HF weights are unavailable."""
    vec = [0.0] * dim
    tokens = text.lower().split()
    if not tokens:
        return vec
    for tok in tokens:
        digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def embed_texts(texts: List[str]) -> tuple[List[List[float]], str]:
    """Generate dense normalized embeddings; returns (vectors, backend_used)."""
    if not texts:
        return [], "none"
    model = _get_sentence_transformer()
    settings = get_ai_settings()
    if model is not None:
        embeddings = model.encode(texts, normalize_embeddings=True)
        return [vec.tolist() for vec in embeddings], settings.embedding_model_name
    return [
        deterministic_fallback_embedding(t, dim=settings.embedding_dimension) for t in texts
    ], "hashed_bow_fallback"
