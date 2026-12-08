from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import (
    AuthenticatedUser,
    TenantContext,
    get_rls_db_session,
    require_permission,
    require_platform_super_admin,
)
from app.database.models import (
    AIConversation,
    AuditLog,
    Comment,
    Community,
    Event,
    FileAccessLog,
    Message,
    ModerationResult,
    Organization,
    OrganizationMember,
    Post,
    PostReport,
    Resource,
    UserProfile,
)

router = APIRouter(prefix="/admin", tags=["admin"])


class OrgToggleIn(BaseModel):
    is_active: bool


@router.get("/org/analytics")
async def get_org_analytics(ctx: TenantContext = Depends(require_permission("analytics.view"))) -> Dict[str, Any]:
    org_id = ctx.organization.id
    since_7d = datetime.now(timezone.utc) - timedelta(days=7)

    total_users = (
        await ctx.db.execute(
            select(func.count(OrganizationMember.id)).where(
                OrganizationMember.organization_id == org_id,
                OrganizationMember.status == "active",
            )
        )
    ).scalar_one()
    new_registrations_7d = (
        await ctx.db.execute(
            select(func.count(OrganizationMember.id)).where(
                OrganizationMember.organization_id == org_id,
                OrganizationMember.joined_at >= since_7d,
            )
        )
    ).scalar_one()
    total_posts = (
        await ctx.db.execute(
            select(func.count(Post.id)).where(Post.organization_id == org_id, Post.deleted_at.is_(None))
        )
    ).scalar_one()
    total_comments = (
        await ctx.db.execute(
            select(func.count(Comment.id)).where(Comment.organization_id == org_id, Comment.deleted_at.is_(None))
        )
    ).scalar_one()
    total_communities = (
        await ctx.db.execute(select(func.count(Community.id)).where(Community.organization_id == org_id))
    ).scalar_one()
    total_messages = (
        await ctx.db.execute(
            select(func.count(Message.id)).where(Message.organization_id == org_id, Message.deleted_at.is_(None))
        )
    ).scalar_one()
    total_events = (
        await ctx.db.execute(select(func.count(Event.id)).where(Event.organization_id == org_id))
    ).scalar_one()
    total_ai_threads = (
        await ctx.db.execute(select(func.count(AIConversation.id)).where(AIConversation.organization_id == org_id))
    ).scalar_one()
    flagged_moderation = (
        await ctx.db.execute(
            select(func.count(ModerationResult.id)).where(
                ModerationResult.organization_id == org_id,
                ModerationResult.flagged == True,  # noqa: E712
            )
        )
    ).scalar_one()
    open_reports = (
        await ctx.db.execute(
            select(func.count(PostReport.id)).where(
                PostReport.organization_id == org_id,
                PostReport.status == "open",
            )
        )
    ).scalar_one()

    return {
        "organization_id": str(org_id),
        "total_users": int(total_users or 0),
        "new_registrations_7d": int(new_registrations_7d or 0),
        "total_posts": int(total_posts or 0),
        "total_comments": int(total_comments or 0),
        "total_communities": int(total_communities or 0),
        "total_messages": int(total_messages or 0),
        "total_events": int(total_events or 0),
        "total_ai_threads": int(total_ai_threads or 0),
        "flagged_moderation_count": int(flagged_moderation or 0),
        "open_reports_count": int(open_reports or 0),
        "storage_used_bytes": ctx.organization.storage_used_bytes,
        "storage_limit_bytes": ctx.organization.storage_limit_bytes,
    }


@router.get("/org/audit-logs")
async def get_org_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    ctx: TenantContext = Depends(require_permission("audit.view")),
):
    rows = (
        await ctx.db.execute(
            select(AuditLog)
            .where(AuditLog.organization_id == ctx.organization.id)
            .order_by(AuditLog.created_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    return [
        {
            "id": str(r.id),
            "actor_user_id": str(r.actor_user_id) if r.actor_user_id else None,
            "action": r.action,
            "target_type": r.target_type,
            "target_id": str(r.target_id) if r.target_id else None,
            "metadata": r.metadata_json,
            "outcome": r.outcome,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.get("/org/file-access-logs")
async def get_org_file_access_logs(
    limit: int = Query(default=50, ge=1, le=200),
    ctx: TenantContext = Depends(require_permission("audit.view")),
):
    rows = (
        await ctx.db.execute(
            select(FileAccessLog)
            .where(FileAccessLog.organization_id == ctx.organization.id)
            .order_by(FileAccessLog.created_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    return [
        {
            "id": str(r.id),
            "resource_id": str(r.resource_id),
            "user_id": str(r.user_id),
            "action": r.action,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


# ---- Platform Super Admin (metadata & health only; NO direct org private content access) ----

@router.get("/platform/overview")
async def platform_overview(
    admin: AuthenticatedUser = Depends(require_platform_super_admin),
    db: AsyncSession = Depends(get_rls_db_session),
):
    orgs = (await db.execute(select(Organization).order_by(Organization.created_at.desc()))).scalars().all()
    total_profiles = (await db.execute(select(func.count(UserProfile.id)))).scalar_one()
    return {
        "total_organizations": len(orgs),
        "active_organizations": sum(1 for o in orgs if o.is_active),
        "total_users": int(total_profiles or 0),
        "total_storage_used_bytes": sum(o.storage_used_bytes for o in orgs),
        "organizations": [
            {
                "id": str(o.id),
                "name": o.name,
                "slug": o.slug,
                "org_type": o.org_type,
                "is_active": o.is_active,
                "subscription_tier": o.subscription_tier,
                "storage_used_bytes": o.storage_used_bytes,
                "storage_limit_bytes": o.storage_limit_bytes,
                "created_at": o.created_at.isoformat(),
            }
            for o in orgs
        ],
    }


@router.patch("/platform/organizations/{org_id}/status")
async def toggle_organization_status(
    org_id: UUID,
    payload: OrgToggleIn,
    admin: AuthenticatedUser = Depends(require_platform_super_admin),
    db: AsyncSession = Depends(get_rls_db_session),
):
    org = (await db.execute(select(Organization).where(Organization.id == org_id))).scalar_one_or_none()
    if org is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found.")
    org.is_active = payload.is_active
    await db.flush()
    return {"id": str(org.id), "is_active": org.is_active}
