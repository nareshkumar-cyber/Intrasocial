from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select

from app.auth.dependencies import TenantContext, get_tenant_context
from app.communities.router import list_communities
from app.database.models import (
    Community,
    Event,
    Hashtag,
    OrganizationMember,
    Post,
    Resource,
    UserProfile,
)
from app.events.router import _can_view_event
from app.resources.router import _can_view_resource
from app.social.router import _can_user_view_post

router = APIRouter(prefix="/search", tags=["search"])


@router.get("")
async def unified_search(
    q: str = Query(min_length=1, max_length=200),
    category: Literal["all", "users", "posts", "communities", "events", "hashtags", "resources"] = "all",
    department_id: Optional[UUID] = None,
    limit: int = Query(default=15, ge=1, le=50),
    ctx: TenantContext = Depends(get_tenant_context),
) -> Dict[str, Any]:
    term = q.strip()
    like_term = f"%{term}%"
    results: Dict[str, List[Dict[str, Any]]] = {}

    if category in ("all", "users"):
        u_stmt = (
            select(UserProfile)
            .join(OrganizationMember, OrganizationMember.user_id == UserProfile.id)
            .where(
                OrganizationMember.organization_id == ctx.organization.id,
                OrganizationMember.status == "active",
                or_(
                    UserProfile.full_name.ilike(like_term),
                    UserProfile.username.ilike(like_term),
                    UserProfile.designation.ilike(like_term),
                ),
            )
        )
        if department_id:
            u_stmt = u_stmt.where(OrganizationMember.department_id == department_id)
        users = (await ctx.db.execute(u_stmt.limit(limit))).scalars().all()
        results["users"] = [
            {"id": str(u.id), "full_name": u.full_name, "username": u.username, "designation": u.designation, "avatar_url": u.avatar_url}
            for u in users
        ]

    if category in ("all", "posts"):
        p_stmt = select(Post).where(
            Post.organization_id == ctx.organization.id,
            Post.deleted_at.is_(None),
            Post.moderation_status != "removed",
            or_(Post.title.ilike(like_term), Post.content.ilike(like_term)),
        )
        if department_id:
            p_stmt = p_stmt.where(Post.department_id == department_id)
        posts = (await ctx.db.execute(p_stmt.order_by(Post.created_at.desc()).limit(limit * 2))).scalars().all()
        visible_posts = []
        for p in posts:
            if await _can_user_view_post(ctx.db, ctx, p):
                visible_posts.append(
                    {"id": str(p.id), "title": p.title, "content": p.content[:220], "post_type": p.post_type, "created_at": p.created_at.isoformat()}
                )
                if len(visible_posts) >= limit:
                    break
        results["posts"] = visible_posts

    if category in ("all", "communities"):
        all_comms = await list_communities(ctx=ctx)
        matched = [
            {"id": str(c.id), "name": c.name, "slug": c.slug, "description": c.description, "member_count": c.member_count}
            for c in all_comms
            if term.lower() in c.name.lower() or term.lower() in c.description.lower()
        ][:limit]
        results["communities"] = matched

    if category in ("all", "events"):
        ev_stmt = select(Event).where(
            Event.organization_id == ctx.organization.id,
            or_(Event.title.ilike(like_term), Event.description.ilike(like_term), Event.location.ilike(like_term)),
        )
        if department_id:
            ev_stmt = ev_stmt.where(Event.department_id == department_id)
        evs = (await ctx.db.execute(ev_stmt.order_by(Event.start_time.asc()).limit(limit * 2))).scalars().all()
        visible_evs = []
        for ev in evs:
            if await _can_view_event(ctx, ev):
                visible_evs.append(
                    {"id": str(ev.id), "title": ev.title, "location": ev.location, "start_time": ev.start_time.isoformat()}
                )
                if len(visible_evs) >= limit:
                    break
        results["events"] = visible_evs

    if category in ("all", "hashtags"):
        tags = (
            await ctx.db.execute(
                select(Hashtag)
                .where(Hashtag.organization_id == ctx.organization.id, Hashtag.tag.ilike(like_term))
                .order_by(Hashtag.usage_count.desc())
                .limit(limit)
            )
        ).scalars().all()
        results["hashtags"] = [{"id": str(t.id), "tag": t.tag, "usage_count": t.usage_count} for t in tags]

    if category in ("all", "resources"):
        r_stmt = select(Resource).where(
            Resource.organization_id == ctx.organization.id,
            Resource.deleted_at.is_(None),
            or_(Resource.title.ilike(like_term), Resource.description.ilike(like_term), Resource.file_name.ilike(like_term)),
        )
        if department_id:
            r_stmt = r_stmt.where(Resource.department_id == department_id)
        res_rows = (await ctx.db.execute(r_stmt.order_by(Resource.created_at.desc()).limit(limit * 2))).scalars().all()
        visible_res = []
        for r in res_rows:
            if await _can_view_resource(ctx, r):
                visible_res.append(
                    {"id": str(r.id), "title": r.title, "file_name": r.file_name, "mime_type": r.mime_type, "file_size_bytes": r.file_size_bytes}
                )
                if len(visible_res) >= limit:
                    break
        results["resources"] = visible_res

    return {"query": term, "organization_id": str(ctx.organization.id), "results": results}
