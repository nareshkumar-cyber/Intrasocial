import math
from typing import Any, Dict, List, Optional
import psycopg
from config import get_ai_settings
from security.guard import verify_chunk_acl


def cosine_similarity(a: List[float], b: List[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def retrieve_accessible_chunks_pg(
    *,
    query_embedding: List[float],
    organization_id: str,
    user_id: str,
    department_id: Optional[str],
    community_ids: List[str],
    limit: int = 15,
) -> List[Dict[str, Any]]:
    """Query pgvector with mandatory pre-retrieval tenant and resource-permission SQL filters."""
    settings = get_ai_settings()
    if not settings.is_database_configured:
        return []

    conninfo = settings.database_sync_url.replace("postgresql+psycopg://", "postgresql://")
    vec_literal = "[" + ",".join(f"{x:.6f}" for x in query_embedding) + "]"

    sql = """
        SELECT
            dc.id::text AS chunk_id,
            dc.document_id::text AS document_id,
            dc.organization_id::text AS organization_id,
            dc.owner_id::text AS owner_id,
            dc.visibility,
            dc.department_id::text AS department_id,
            dc.community_id::text AS community_id,
            dc.content,
            dc.is_active,
            d.title AS source_title,
            1 - (dc.embedding <=> %s::vector) AS similarity_score
        FROM public.document_chunks dc
        JOIN public.documents d ON d.id = dc.document_id
        WHERE dc.organization_id = %s::uuid
          AND dc.is_active = true
          AND d.status = 'active'
          AND (
              dc.owner_id = %s::uuid
              OR dc.visibility = 'organization'
              OR (dc.visibility = 'department' AND %s::uuid IS NOT NULL AND dc.department_id = %s::uuid)
              OR (dc.visibility = 'community' AND dc.community_id = ANY(%s::uuid[]))
          )
        ORDER BY dc.embedding <=> %s::vector ASC
        LIMIT %s
    """
    with psycopg.connect(conninfo) as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql,
                (
                    vec_literal,
                    organization_id,
                    user_id,
                    department_id,
                    department_id,
                    community_ids or [],
                    vec_literal,
                    limit,
                ),
            )
            cols = [desc[0] for desc in cur.description]
            rows = [dict(zip(cols, row)) for row in cur.fetchall()]

    # Post-retrieval mandatory verification
    return [
        r
        for r in rows
        if verify_chunk_acl(
            r,
            organization_id=organization_id,
            user_id=user_id,
            department_id=department_id,
            community_ids=community_ids,
        )
    ]
