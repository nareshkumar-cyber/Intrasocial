import time
from typing import Any, Dict, List, Optional
from fastapi import FastAPI, Header, HTTPException, status
from pydantic import BaseModel, Field

from chunking.chunker import chunk_text
from config import get_ai_settings
from embeddings.embedder import embed_texts
from generation.generator import generate_rag_answer, run_content_assistant
from ingestion.extractor import clean_and_normalize_text, compute_content_hash, extract_text_from_bytes
from moderation.classifier import moderate_content
from reranking.reranker import rerank_candidates
from retrieval.retriever import cosine_similarity, retrieve_accessible_chunks_pg
from security.guard import verify_chunk_acl

app = FastAPI(title="IntraSocial AI Engine", version="0.2.0")


def _verify_internal_secret(x_internal_secret: Optional[str]) -> None:
    settings = get_ai_settings()
    if settings.internal_service_secret and "CHANGE_ME" not in settings.internal_service_secret:
        if x_internal_secret != settings.internal_service_secret:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid internal service secret.")


class IngestTextIn(BaseModel):
    title: str
    text: str
    source_type: str = "resource"
    source_id: str
    organization_id: str
    owner_id: str
    visibility: str = "organization"
    department_id: Optional[str] = None
    community_id: Optional[str] = None


class IngestChunkOut(BaseModel):
    chunk_index: int
    content: str
    token_count: int
    metadata: Dict[str, Any]
    embedding: List[float]


class IngestResponse(BaseModel):
    content_hash: str
    embedding_backend: str
    chunks: List[IngestChunkOut]


class RAGQueryIn(BaseModel):
    query: str = Field(min_length=2, max_length=2000)
    organization_id: str
    user_id: str
    department_id: Optional[str] = None
    community_ids: List[str] = []
    top_k: int = Field(default=5, ge=1, le=15)
    # Optional pre-fetched candidate chunks (used when caller supplies DB-filtered chunks directly)
    candidate_chunks: Optional[List[Dict[str, Any]]] = None


class ModerateIn(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    recent_hashes: List[str] = []


class AssistantIn(BaseModel):
    task: str
    text: str = Field(min_length=1, max_length=20000)
    context: Optional[str] = None


@app.get("/health")
async def health():
    settings = get_ai_settings()
    return {
        "status": "ok",
        "service": settings.service_name,
        "embedding_model": settings.embedding_model_name,
        "reranker_model": settings.reranker_model_name,
        "hf_hub_offline": settings.hf_hub_offline,
        "integrations": {
            "database": "configured" if settings.is_database_configured else "unconfigured",
            "llm": "configured" if settings.is_llm_configured else "unconfigured",
            "llm_provider": settings.llm_provider,
        },
    }


@app.post("/ingest/text", response_model=IngestResponse)
async def ingest_text(
    payload: IngestTextIn,
    x_internal_secret: Optional[str] = Header(default=None),
):
    _verify_internal_secret(x_internal_secret)
    clean_text = clean_and_normalize_text(payload.text)
    content_hash = compute_content_hash(clean_text)
    chunks = chunk_text(
        clean_text,
        base_metadata={
            "title": payload.title,
            "source_type": payload.source_type,
            "source_id": payload.source_id,
            "organization_id": payload.organization_id,
        },
    )
    vectors, backend_used = embed_texts([c.content for c in chunks])
    out_chunks = [
        IngestChunkOut(
            chunk_index=c.chunk_index,
            content=c.content,
            token_count=c.token_count,
            metadata=c.metadata,
            embedding=vec,
        )
        for c, vec in zip(chunks, vectors)
    ]
    return IngestResponse(content_hash=content_hash, embedding_backend=backend_used, chunks=out_chunks)


@app.post("/rag/query")
async def rag_query(
    payload: RAGQueryIn,
    x_internal_secret: Optional[str] = Header(default=None),
):
    _verify_internal_secret(x_internal_secret)
    t0 = time.monotonic()
    q_vecs, embed_backend = embed_texts([payload.query])
    q_vec = q_vecs[0]

    if payload.candidate_chunks is not None:
        # Enforce strict tenant & resource ACL verification on supplied chunks
        candidates = []
        for ch in payload.candidate_chunks:
            if not verify_chunk_acl(
                ch,
                organization_id=payload.organization_id,
                user_id=payload.user_id,
                department_id=payload.department_id,
                community_ids=payload.community_ids,
            ):
                continue
            ch_copy = dict(ch)
            if "embedding" in ch_copy and isinstance(ch_copy["embedding"], list):
                ch_copy["similarity_score"] = cosine_similarity(q_vec, ch_copy["embedding"])
            else:
                ch_copy["similarity_score"] = float(ch_copy.get("similarity_score", 0.0))
            candidates.append(ch_copy)
        candidates.sort(key=lambda x: x["similarity_score"], reverse=True)
        candidates = candidates[: payload.top_k * 3]
    else:
        candidates = retrieve_accessible_chunks_pg(
            query_embedding=q_vec,
            organization_id=payload.organization_id,
            user_id=payload.user_id,
            department_id=payload.department_id,
            community_ids=payload.community_ids,
            limit=payload.top_k * 3,
        )

    reranked, rerank_backend = rerank_candidates(payload.query, candidates, top_k=payload.top_k)
    result = await generate_rag_answer(payload.query, reranked)
    result["latency_ms"] = int((time.monotonic() - t0) * 1000)
    result["embedding_backend"] = embed_backend
    result["reranker_backend"] = rerank_backend
    return result


@app.post("/moderate")
async def moderate(
    payload: ModerateIn,
    x_internal_secret: Optional[str] = Header(default=None),
):
    _verify_internal_secret(x_internal_secret)
    return moderate_content(payload.text, recent_hashes=payload.recent_hashes)


@app.post("/assist")
async def content_assist(
    payload: AssistantIn,
    x_internal_secret: Optional[str] = Header(default=None),
):
    _verify_internal_secret(x_internal_secret)
    return await run_content_assistant(payload.task, payload.text, context=payload.context)
