from datetime import datetime, timezone
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, update

from app.auth.dependencies import TenantContext, get_tenant_context
from app.database.models import Notification, NotificationPreference

router = APIRouter(prefix="/notifications", tags=["notifications"])


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    recipient_id: UUID
    actor_id: Optional[UUID] = None
    notification_type: str
    title: str
    body: str
    entity_type: str
    entity_id: Optional[UUID] = None
    is_read: bool
    read_at: Optional[datetime] = None
    created_at: datetime


class NotificationPreferencesUpdate(BaseModel):
    in_app_enabled: Optional[bool] = None
    browser_push_enabled: Optional[bool] = None
    email_digest_enabled: Optional[bool] = None
    muted_types: Optional[List[str]] = None


class NotificationPreferencesOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    organization_id: UUID
    user_id: UUID
    in_app_enabled: bool
    browser_push_enabled: bool
    email_digest_enabled: bool
    muted_types: List[str]


@router.get("", response_model=List[NotificationOut])
async def list_notifications(
    unread_only: bool = False,
    limit: int = Query(default=40, ge=1, le=100),
    ctx: TenantContext = Depends(get_tenant_context),
):
    stmt = select(Notification).where(
        Notification.organization_id == ctx.organization.id,
        Notification.recipient_id == ctx.user.user_id,
    )
    if unread_only:
        stmt = stmt.where(Notification.is_read == False)  # noqa: E712
    rows = (await ctx.db.execute(stmt.order_by(Notification.created_at.desc()).limit(limit))).scalars().all()
    return [NotificationOut.model_validate(n) for n in rows]


@router.post("/{notification_id}/read")
async def mark_read(notification_id: UUID, ctx: TenantContext = Depends(get_tenant_context)):
    notif = (
        await ctx.db.execute(
            select(Notification).where(
                Notification.id == notification_id,
                Notification.organization_id == ctx.organization.id,
                Notification.recipient_id == ctx.user.user_id,
            )
        )
    ).scalar_one_or_none()
    if notif is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found.")
    notif.is_read = True
    notif.read_at = datetime.now(timezone.utc)
    return {"is_read": True}


@router.post("/read-all")
async def mark_all_read(ctx: TenantContext = Depends(get_tenant_context)):
    now = datetime.now(timezone.utc)
    await ctx.db.execute(
        update(Notification)
        .where(
            Notification.organization_id == ctx.organization.id,
            Notification.recipient_id == ctx.user.user_id,
            Notification.is_read == False,  # noqa: E712
        )
        .values(is_read=True, read_at=now)
    )
    return {"marked_all_read": True}


@router.get("/preferences", response_model=NotificationPreferencesOut)
async def get_preferences(ctx: TenantContext = Depends(get_tenant_context)):
    pref = (
        await ctx.db.execute(
            select(NotificationPreference).where(
                NotificationPreference.organization_id == ctx.organization.id,
                NotificationPreference.user_id == ctx.user.user_id,
            )
        )
    ).scalar_one_or_none()
    if pref is None:
        pref = NotificationPreference(organization_id=ctx.organization.id, user_id=ctx.user.user_id)
        ctx.db.add(pref)
        await ctx.db.flush()
    return NotificationPreferencesOut.model_validate(pref)


@router.patch("/preferences", response_model=NotificationPreferencesOut)
async def update_preferences(
    payload: NotificationPreferencesUpdate,
    ctx: TenantContext = Depends(get_tenant_context),
):
    pref = (
        await ctx.db.execute(
            select(NotificationPreference).where(
                NotificationPreference.organization_id == ctx.organization.id,
                NotificationPreference.user_id == ctx.user.user_id,
            )
        )
    ).scalar_one_or_none()
    if pref is None:
        pref = NotificationPreference(organization_id=ctx.organization.id, user_id=ctx.user.user_id)
        ctx.db.add(pref)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(pref, k, v)
    await ctx.db.flush()
    return NotificationPreferencesOut.model_validate(pref)
