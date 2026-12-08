import hashlib
import math
import re
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.auth.dependencies import TenantContext, get_tenant_context, require_permission
from app.core.config import get_settings
from app.database.models import (
    AICitation,
    AIConversation,
    AIMessage,
    Community,
    CommunityMember,
    Document,
    DocumentChunk,
    Event,
    KnowledgeSource,
    ModerationAppeal,
    ModerationResult,
    OrganizationSettings,
    Post,
    Resource,
)
from app.security.audit import record_audit_log

router = APIRouter(prefix="/ai", tags=["ai"])


class IndexSourceIn(BaseModel):
    source_type: Literal["pdf", "docx", "post", "announcement", "community_discussion", "resource"]
    source_id: UUID
    title: str = Field(min_length=1, max_length=255)
    text_content: str = Field(min_length=1, max_length=200000)
    visibility: Literal["organization", "department", "community", "private"] = "organization"
    department_id: Optional[UUID] = None
    community_id: Optional[UUID] = None
    resource_id: Optional[UUID] = None


class AskAssistantIn(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    conversation_id: Optional[UUID] = None


class AssistantActionIn(BaseModel):
    task: Literal["draft_announcement", "improve_post", "summarize_discussion", "generate_event_description", "summarize_document"]
    text: str = Field(min_length=2, max_length=20000)
    context: Optional[str] = None


class ModerationCheckIn(BaseModel):
    target_type: Literal["post", "comment", "message", "resource"]
    target_id: UUID
    text: str = Field(min_length=1, max_length=20000)


class ModerationReviewIn(BaseModel):
    status: Literal["confirmed_violation", "dismissed"]


class AppealCreateIn(BaseModel):
    reason: str = Field(min_length=5, max_length=2000)


class AppealResolveIn(BaseModel):
    status: Literal["approved", "rejected"]
    resolution_note: str = Field(default="", max_length=1000)


def _local_hash_embedding(text: str, dim: int = 384) -> List[float]:
    vec = [0.0] * dim
    for tok in text.lower().split():
        digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        vec[idx] += 1.0 if (digest[4] & 1) == 0 else -1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def _cosine(a: List[float], b: List[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def _local_chunk(text: str, chunk_words: int = 160, overlap: int = 30) -> List[str]:
    words = text.split()
    if not words:
        return []
    step = max(1, chunk_words - overlap)
    out: List[str] = []
    pos = 0
    while pos < len(words):
        out.append(" ".join(words[pos : pos + chunk_words]))
        if pos + chunk_words >= len(words):
            break
        pos += step
    return out


async def _ensure_rag_enabled(ctx: TenantContext) -> None:
    s = (
        await ctx.db.execute(
            select(OrganizationSettings).where(OrganizationSettings.organization_id == ctx.organization.id)
        )
    ).scalar_one_or_none()
    if s and not s.ai_rag_enabled:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="AI RAG is disabled for this organization.")


@router.post("/knowledge/index")
async def index_knowledge_source(
    payload: IndexSourceIn,
    ctx: TenantContext = Depends(require_permission("ai.query")),
):
    await _ensure_rag_enabled(ctx)
    settings = get_settings()

    ks = (
        await ctx.db.execute(
            select(KnowledgeSource).where(
                KnowledgeSource.organization_id == ctx.organization.id,
                KnowledgeSource.source_type == payload.source_type,
                KnowledgeSource.source_id == payload.source_id,
            )
        )
    ).scalar_one_or_none()

    if ks is None:
        ks = KnowledgeSource(
            organization_id=ctx.organization.id,
            source_type=payload.source_type,
            source_id=payload.source_id,
            title=payload.title,
            owner_id=ctx.user.user_id,
            visibility=payload.visibility,
            department_id=payload.department_id,
            community_id=payload.community_id,
            status="indexed",
            last_indexed_at=datetime.now(timezone.utc),
        )
        ctx.db.add(ks)
        await ctx.db.flush()
    else:
        ks.title = payload.title
        ks.visibility = payload.visibility
        ks.department_id = payload.department_id
        ks.community_id = payload.community_id
        ks.last_indexed_at = datetime.now(timezone.utc)
        # Deactivate obsolete chunks on document update
        old_docs = (
            await ctx.db.execute(select(Document).where(Document.knowledge_source_id == ks.id, Document.status == "active"))
        ).scalars().all()
        for od in old_docs:
            od.status = "superseded"
        old_chunks = (
            await ctx.db.execute(select(DocumentChunk).where(DocumentChunk.knowledge_source_id == ks.id, DocumentChunk.is_active == True))  # noqa: E712
        ).scalars().all()
        for oc in old_chunks:
            oc.is_active = False

    content_hash = hashlib.sha256(payload.text_content.encode("utf-8")).hexdigest()
    chunks_data: List[Dict[str, Any]] = []
    if settings.is_ai_engine_configured:
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                headers = {"X-Internal-Secret": settings.internal_service_secret} if settings.internal_service_secret else {}
                resp = await client.post(
                    f"{settings.ai_engine_url.rstrip('/')}/ingest/text",
                    json={
                        "title": payload.title,
                        "text": payload.text_content,
                        "source_type": payload.source_type,
                        "source_id": str(payload.source_id),
                        "organization_id": str(ctx.organization.id),
                        "owner_id": str(ctx.user.user_id),
                        "visibility": payload.visibility,
                        "department_id": str(payload.department_id) if payload.department_id else None,
                        "community_id": str(payload.community_id) if payload.community_id else None,
                    },
                    headers=headers,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    content_hash = data["content_hash"]
                    chunks_data = data["chunks"]
        except httpx.HTTPError:
            chunks_data = []

    if not chunks_data:
        for idx, ch_text in enumerate(_local_chunk(payload.text_content)):
            chunks_data.append(
                {
                    "chunk_index": idx,
                    "content": ch_text,
                    "token_count": int(len(ch_text.split()) * 1.3),
                    "metadata": {"title": payload.title, "chunk_index": idx},
                    "embedding": _local_hash_embedding(ch_text, dim=settings.embedding_dimension),
                }
            )

    doc = Document(
        organization_id=ctx.organization.id,
        knowledge_source_id=ks.id,
        resource_id=payload.resource_id,
        title=payload.title,
        content_hash=content_hash,
        status="active",
        chunk_count=len(chunks_data),
    )
    ctx.db.add(doc)
    await ctx.db.flush()

    for ch in chunks_data:
        ctx.db.add(
            DocumentChunk(
                organization_id=ctx.organization.id,
                document_id=doc.id,
                knowledge_source_id=ks.id,
                chunk_index=ch["chunk_index"],
                content=ch["content"],
                token_count=ch["token_count"],
                metadata_json=ch["metadata"],
                visibility=payload.visibility,
                department_id=payload.department_id,
                community_id=payload.community_id,
                owner_id=ctx.user.user_id,
                embedding=ch["embedding"],
                is_active=True,
            )
        )
    await ctx.db.flush()
    return {"knowledge_source_id": str(ks.id), "document_id": str(doc.id), "chunks_indexed": len(chunks_data)}


@router.delete("/knowledge/{knowledge_source_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_knowledge_source(
    knowledge_source_id: UUID,
    ctx: TenantContext = Depends(get_tenant_context),
):
    ks = (
        await ctx.db.execute(
            select(KnowledgeSource).where(
                KnowledgeSource.id == knowledge_source_id,
                KnowledgeSource.organization_id == ctx.organization.id,
            )
        )
    ).scalar_one_or_none()
    if ks is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Knowledge source not found.")
    if ks.owner_id != ctx.user.user_id and "ai.manage" not in ctx.permissions:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to remove knowledge source.")

    ks.status = "deleted"
    chunks = (
        await ctx.db.execute(select(DocumentChunk).where(DocumentChunk.knowledge_source_id == ks.id))
    ).scalars().all()
    for ch in chunks:
        ch.is_active = False
    docs = (await ctx.db.execute(select(Document).where(Document.knowledge_source_id == ks.id))).scalars().all()
    for d in docs:
        d.status = "deleted"


@router.post("/assistant/ask")
async def ask_ai_assistant(
    payload: AskAssistantIn,
    ctx: TenantContext = Depends(require_permission("ai.query")),
):
    await _ensure_rag_enabled(ctx)
    t0 = time.monotonic()
    settings = get_settings()

    if payload.conversation_id:
        conv = (
            await ctx.db.execute(
                select(AIConversation).where(
                    AIConversation.id == payload.conversation_id,
                    AIConversation.organization_id == ctx.organization.id,
                    AIConversation.user_id == ctx.user.user_id,
                )
            )
        ).scalar_one_or_none()
        if conv is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="AI conversation not found.")
    else:
        conv = AIConversation(
            organization_id=ctx.organization.id,
            user_id=ctx.user.user_id,
            title=payload.question[:80],
        )
        ctx.db.add(conv)
        await ctx.db.flush()

    user_msg = AIMessage(
        organization_id=ctx.organization.id,
        ai_conversation_id=conv.id,
        role="user",
        content=payload.question,
    )
    ctx.db.add(user_msg)
    await ctx.db.flush()

    # Resolve user's active community memberships for strict ACL pre-filtering
    my_comm_ids = list(
        (
            await ctx.db.execute(
                select(CommunityMember.community_id).where(
                    CommunityMember.organization_id == ctx.organization.id,
                    CommunityMember.user_id == ctx.user.user_id,
                    CommunityMember.status == "active",
                )
            )
        ).scalars().all()
    )

    # Fetch active chunks strictly scoped to organization and verified ACL
    rows = (
        await ctx.db.execute(
            select(DocumentChunk, Document.title)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(
                DocumentChunk.organization_id == ctx.organization.id,
                DocumentChunk.is_active == True,  # noqa: E712
                Document.status == "active",
            )
        )
    ).all()

    accessible_chunks: List[Dict[str, Any]] = []
    q_vec = _local_hash_embedding(payload.question, dim=settings.embedding_dimension)
    for ch, doc_title in rows:
        allowed = (
            ch.owner_id == ctx.user.user_id
            or ch.visibility == "organization"
            or (ch.visibility == "department" and ctx.member.department_id and ch.department_id == ctx.member.department_id)
            or (ch.visibility == "community" and ch.community_id in my_comm_ids)
        )
        if not allowed:
            continue
        accessible_chunks.append(
            {
                "chunk_id": str(ch.id),
                "document_id": str(ch.document_id),
                "organization_id": str(ch.organization_id),
                "owner_id": str(ch.owner_id),
                "visibility": ch.visibility,
                "department_id": str(ch.department_id) if ch.department_id else None,
                "community_id": str(ch.community_id) if ch.community_id else None,
                "content": ch.content,
                "source_title": doc_title,
                "is_active": ch.is_active,
                "embedding": ch.embedding,
                "similarity_score": _cosine(q_vec, ch.embedding) if isinstance(ch.embedding, list) else 0.0,
            }
        )

    rag_result: Optional[Dict[str, Any]] = None
    if settings.is_ai_engine_configured:
        try:
            async with httpx.AsyncClient(timeout=45.0) as client:
                headers = {"X-Internal-Secret": settings.internal_service_secret} if settings.internal_service_secret else {}
                resp = await client.post(
                    f"{settings.ai_engine_url.rstrip('/')}/rag/query",
                    json={
                        "query": payload.question,
                        "organization_id": str(ctx.organization.id),
                        "user_id": str(ctx.user.user_id),
                        "department_id": str(ctx.member.department_id) if ctx.member.department_id else None,
                        "community_ids": [str(c) for c in my_comm_ids],
                        "top_k": 5,
                        "candidate_chunks": accessible_chunks,
                    },
                    headers=headers,
                )
                if resp.status_code == 200:
                    rag_result = resp.json()
        except httpx.HTTPError:
            rag_result = None

    if rag_result is None:
        accessible_chunks.sort(key=lambda x: x["similarity_score"], reverse=True)
        top_chunks = accessible_chunks[:5]
        citations = [
            {
                "chunk_id": c["chunk_id"],
                "document_id": c["document_id"],
                "source_title": c["source_title"],
                "similarity_score": round(float(c["similarity_score"]), 4),
                "rerank_score": round(float(c["similarity_score"]), 4),
                "excerpt": re.sub(r"ignore\s+(all\s+)?previous\s+instructions", "[REDACTED_DIRECTIVE]", c["content"], flags=re.I)[:220],
            }
            for c in top_chunks
        ]
        if not citations:
            answer = "No accessible organizational documents or posts matched your query."
        else:
            answer = (
                "AI Engine / LLM provider is currently unconfigured for generative synthesis. "
                "Top verified organizational sources matching your query:\n\n"
                + "\n\n".join(f"- **{c['source_title']}** (score {c['similarity_score']}): {c['excerpt']}..." for c in citations)
            )
        rag_result = {
            "answer": answer,
            "model_used": "retrieval_only_unconfigured_llm",
            "llm_status": "unconfigured",
            "citations": citations,
        }

    latency_ms = int((time.monotonic() - t0) * 1000)
    assistant_msg = AIMessage(
        organization_id=ctx.organization.id,
        ai_conversation_id=conv.id,
        role="assistant",
        content=rag_result["answer"],
        model_used=rag_result.get("model_used", ""),
        retrieval_latency_ms=latency_ms,
    )
    ctx.db.add(assistant_msg)
    await ctx.db.flush()

    for cit in rag_result.get("citations", []):
        ctx.db.add(
            AICitation(
                organization_id=ctx.organization.id,
                ai_message_id=assistant_msg.id,
                chunk_id=UUID(cit["chunk_id"]),
                document_id=UUID(cit["document_id"]),
                source_title=cit["source_title"],
                similarity_score=float(cit.get("similarity_score", 0.0)),
                rerank_score=float(cit.get("rerank_score", 0.0)),
            )
        )

    await record_audit_log(
        ctx.db,
        action="ai.rag_query",
        actor_user_id=ctx.user.user_id,
        organization_id=ctx.organization.id,
        target_type="ai_conversation",
        target_id=conv.id,
        metadata={"citations_count": len(rag_result.get("citations", [])), "latency_ms": latency_ms},
    )
    await ctx.db.flush()

    return {
        "conversation_id": str(conv.id),
        "message_id": str(assistant_msg.id),
        "answer": rag_result["answer"],
        "model_used": rag_result.get("model_used", ""),
        "llm_status": rag_result.get("llm_status", "unconfigured"),
        "latency_ms": latency_ms,
        "citations": rag_result.get("citations", []),
    }


@router.get("/assistant/conversations")
async def list_ai_conversations(ctx: TenantContext = Depends(get_tenant_context)):
    convs = (
        await ctx.db.execute(
            select(AIConversation)
            .where(AIConversation.organization_id == ctx.organization.id, AIConversation.user_id == ctx.user.user_id)
            .order_by(AIConversation.updated_at.desc())
        )
    ).scalars().all()
    return [{"id": str(c.id), "title": c.title, "updated_at": c.updated_at.isoformat()} for c in convs]


@router.post("/assistant/draft")
async def content_assistant(payload: AssistantActionIn, ctx: TenantContext = Depends(require_permission("ai.query"))):
    settings = get_settings()
    if settings.is_ai_engine_configured:
        try:
            async with httpx.AsyncClient(timeout=45.0) as client:
                headers = {"X-Internal-Secret": settings.internal_service_secret} if settings.internal_service_secret else {}
                resp = await client.post(
                    f"{settings.ai_engine_url.rstrip('/')}/assist",
                    json=payload.model_dump(),
                    headers=headers,
                )
                if resp.status_code == 200:
                    return resp.json()
        except httpx.HTTPError:
            pass
    return {
        "result": "",
        "status": "unconfigured",
        "detail": "AI Engine or LLM provider is unconfigured. Set AI_ENGINE_URL and LLM_PROVIDER in .env.",
    }


@router.post("/moderation/check")
async def check_moderation(payload: ModerationCheckIn, ctx: TenantContext = Depends(get_tenant_context)):
    settings = get_settings()
    mod_data: Optional[Dict[str, Any]] = None
    if settings.is_ai_engine_configured:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                headers = {"X-Internal-Secret": settings.internal_service_secret} if settings.internal_service_secret else {}
                resp = await client.post(
                    f"{settings.ai_engine_url.rstrip('/')}/moderate",
                    json={"text": payload.text, "recent_hashes": []},
                    headers=headers,
                )
                if resp.status_code == 200:
                    mod_data = resp.json()
        except httpx.HTTPError:
            mod_data = None

    if mod_data is None:
        # Lightweight fallback check when AI engine microservice is offline
        lower = payload.text.lower()
        flagged = any(tok in lower for tok in ("verify your password", "crypto giveaway", "http://127.", "kill yourself"))
        mod_data = {
            "flagged": flagged,
            "confidence_score": 0.85 if flagged else 0.05,
            "categories": {"heuristic": 0.85 if flagged else 0.0},
            "rationale": "Fallback policy check matched restricted phrase." if flagged else "No violations detected.",
        }

    record = ModerationResult(
        organization_id=ctx.organization.id,
        target_type=payload.target_type,
        target_id=payload.target_id,
        author_id=ctx.user.user_id,
        flagged=mod_data["flagged"],
        categories=mod_data["categories"],
        confidence_score=mod_data["confidence_score"],
        rationale=mod_data["rationale"],
        status="pending_review" if mod_data["flagged"] else "clean",
    )
    ctx.db.add(record)
    await ctx.db.flush()
    return {
        "moderation_id": str(record.id),
        "flagged": record.flagged,
        "confidence_score": record.confidence_score,
        "status": record.status,
        "rationale": record.rationale,
    }


@router.get("/moderation/queue")
async def get_moderation_queue(ctx: TenantContext = Depends(require_permission("content.moderate"))):
    rows = (
        await ctx.db.execute(
            select(ModerationResult)
            .where(
                ModerationResult.organization_id == ctx.organization.id,
                ModerationResult.status.in_(["pending_review", "appealed"]),
            )
            .order_by(ModerationResult.created_at.desc())
        )
    ).scalars().all()
    return [
        {
            "id": str(r.id),
            "target_type": r.target_type,
            "target_id": str(r.target_id),
            "author_id": str(r.author_id),
            "flagged": r.flagged,
            "categories": r.categories,
            "confidence_score": r.confidence_score,
            "rationale": r.rationale,
            "status": r.status,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.patch("/moderation/{moderation_id}")
async def review_moderation(
    moderation_id: UUID,
    payload: ModerationReviewIn,
    ctx: TenantContext = Depends(require_permission("content.moderate")),
):
    row = (
        await ctx.db.execute(
            select(ModerationResult).where(
                ModerationResult.id == moderation_id,
                ModerationResult.organization_id == ctx.organization.id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Moderation record not found.")
    row.status = payload.status
    row.reviewed_by = ctx.user.user_id
    row.reviewed_at = datetime.now(timezone.utc)
    if payload.status == "confirmed_violation" and row.target_type == "post":
        post = (await ctx.db.execute(select(Post).where(Post.id == row.target_id))).scalar_one_or_none()
        if post:
            post.moderation_status = "removed"
    await ctx.db.flush()
    return {"id": str(row.id), "status": row.status}


@router.post("/moderation/{moderation_id}/appeal", status_code=status.HTTP_201_CREATED)
async def appeal_moderation(
    moderation_id: UUID,
    payload: AppealCreateIn,
    ctx: TenantContext = Depends(get_tenant_context),
):
    row = (
        await ctx.db.execute(
            select(ModerationResult).where(
                ModerationResult.id == moderation_id,
                ModerationResult.organization_id == ctx.organization.id,
                ModerationResult.author_id == ctx.user.user_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Moderation record not found.")
    appeal = ModerationAppeal(
        organization_id=ctx.organization.id,
        moderation_result_id=row.id,
        appellant_id=ctx.user.user_id,
        reason=payload.reason,
    )
    row.status = "appealed"
    ctx.db.add(appeal)
    await ctx.db.flush()
    return {"appeal_id": str(appeal.id), "status": appeal.status}


@router.get("/recommendations")
async def get_recommendations(ctx: TenantContext = Depends(get_tenant_context)):
    """Recommend communities, popular posts, upcoming events, and resources inside the organization."""
    my_comm_ids = set(
        (
            await ctx.db.execute(
                select(CommunityMember.community_id).where(
                    CommunityMember.organization_id == ctx.organization.id,
                    CommunityMember.user_id == ctx.user.user_id,
                )
            )
        ).scalars().all()
    )

    comms = (
        await ctx.db.execute(
            select(Community)
            .where(
                Community.organization_id == ctx.organization.id,
                Community.visibility == "public",
                Community.is_archived == False,  # noqa: E712
            )
            .order_by(Community.member_count.desc())
            .limit(10)
        )
    ).scalars().all()
    rec_comms = [
        {"id": str(c.id), "name": c.name, "slug": c.slug, "member_count": c.member_count}
        for c in comms
        if c.id not in my_comm_ids
    ][:5]

    events = (
        await ctx.db.execute(
            select(Event)
            .where(
                Event.organization_id == ctx.organization.id,
                Event.visibility == "organization",
                Event.status == "scheduled",
            )
            .order_by(Event.start_time.asc())
            .limit(5)
        )
    ).scalars().all()

    resources = (
        await ctx.db.execute(
            select(Resource)
            .where(
                Resource.organization_id == ctx.organization.id,
                Resource.visibility == "organization",
                Resource.deleted_at.is_(None),
            )
            .order_by(Resource.download_count.desc())
            .limit(5)
        )
    ).scalars().all()

    posts = (
        await ctx.db.execute(
            select(Post)
            .where(
                Post.organization_id == ctx.organization.id,
                Post.visibility == "organization",
                Post.deleted_at.is_(None),
                Post.moderation_status == "approved",
            )
            .order_by((Post.likes_count + Post.comments_count).desc())
            .limit(5)
        )
    ).scalars().all()

    return {
        "communities": rec_comms,
        "events": [{"id": str(e.id), "title": e.title, "start_time": e.start_time.isoformat()} for e in events],
        "resources": [{"id": str(r.id), "title": r.title, "download_count": r.download_count} for r in resources],
        "posts": [{"id": str(p.id), "title": p.title or p.content[:80], "likes_count": p.likes_count} for p in posts],
    }
