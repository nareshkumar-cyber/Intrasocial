from typing import List, Optional, Tuple
from config import get_ai_settings

_reranker_instance = None
_reranker_error: Optional[str] = None


def _get_cross_encoder():
    global _reranker_instance, _reranker_error
    if _reranker_instance is not None:
        return _reranker_instance
    if _reranker_error is not None:
        return None
    settings = get_ai_settings()
    try:
        from sentence_transformers import CrossEncoder

        _reranker_instance = CrossEncoder(
            settings.reranker_model_name,
            local_files_only=settings.hf_hub_offline,
        )
        return _reranker_instance
    except Exception as exc:
        _reranker_error = str(exc)
        return None


def rerank_candidates(query: str, chunks: List[dict], top_k: int = 5) -> Tuple[List[dict], str]:
    """Rerank retrieved chunks using CrossEncoder or lexical overlap fallback."""
    if not chunks:
        return [], "none"
    model = _get_cross_encoder()
    if model is not None:
        pairs = [(query, c["content"]) for c in chunks]
        scores = model.predict(pairs)
        for c, s in zip(chunks, scores):
            c["rerank_score"] = float(s)
        ranked = sorted(chunks, key=lambda x: x["rerank_score"], reverse=True)[:top_k]
        return ranked, get_ai_settings().reranker_model_name

    query_terms = {w.lower() for w in query.split() if len(w) > 2}
    for c in chunks:
        doc_terms = {w.lower() for w in c["content"].split()}
        overlap = len(query_terms & doc_terms) / max(1, len(query_terms))
        c["rerank_score"] = float(0.7 * c.get("similarity_score", 0.0) + 0.3 * overlap)
    ranked = sorted(chunks, key=lambda x: x["rerank_score"], reverse=True)[:top_k]
    return ranked, "hybrid_lexical_fallback"
