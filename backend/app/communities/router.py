from datetime import datetime, timezone
from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import TenantContext, get_tenant_context
from app.communities.schemas import (
    CommunityCreate,
    CommunityInviteIn,
    CommunityMemberOut,
    CommunityMemberUpdate,
    CommunityOut,
    CommunityUpdate,
)
from app.database.models import (
    Community,
    CommunityInvitation,
    CommunityMember,
    Conversation,
    ConversationMember,
    Notification,
    OrganizationMember,
    UserProfile,
)

router = APIRouter(prefix="/communities", tags=["communities"])


async def _get_community_or_404(db: AsyncSession, ctx: TenantContext, community_id: UUID) -> Community:
    c = (
        await db.execute(
            select(Community).where(Community.id == community_id, Community.organization_id == ctx.organization.id)
        )
    ).scalar_one_or_none()
    if c is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Community not found.")
    return c


async def _is_community_mod(db: AsyncSession, ctx: TenantContext, community_id: UUID) -> bool:
    if "community.manage_all" in ctx.permissions:
        return True
    cm = (
        await db.execute(
            select(CommunityMember).where(
                CommunityMember.community_id == community_id,
                CommunityMember.user_id == ctx.user.user_id,
                CommunityMember.status == "active",
            )
        )
    ).scalar_one_or_none()
    return bool(cm and cm.role in ("admin", "moderator"))


@router.post("", response_model=CommunityOut, status_code=status.HTTP_201_CREATED)
async def create_community(payload: CommunityCreate, ctx: TenantContext = Depends(get_tenant_context)):
    existing = (
        await ctx.db.execute(
            select(Community).where(
                Community.organization_id == ctx.organization.id,
                Community.slug == payload.slug,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Community slug already exists.")

    community = Community(
        organization_id=ctx.organization.id,
        department_id=payload.department_id,
        name=payload.name,
        slug=payload.slug,
        description=payload.description,
        visibility=payload.visibility,
        join_policy=payload.join_policy,
        logo_url=payload.logo_url,
        cover_url=payload.cover_url,
        created_by=ctx.user.user_id,
        member_count=1,
    )
    ctx.db.add(community)
    await ctx.db.flush()

    ctx.db.add(
        CommunityMember(
            organization_id=ctx.organization.id,
            community_id=community.id,
            user_id=ctx.user.user_id,
            role="admin",
            status="active",
        )
    )

    # Create default community discussion channel
    channel = Conversation(
        organization_id=ctx.organization.id,
        conversation_type="community_channel",
        title=f"#{community.name}",
        community_id=community.id,
        created_by=ctx.user.user_id,
    )
    ctx.db.add(channel)
    await ctx.db.flush()
    ctx.db.add(
        ConversationMember(
            organization_id=ctx.organization.id,
            conversation_id=channel.id,
            user_id=ctx.user.user_id,
            role="owner",
        )
    )
    await ctx.db.flush()

    out = CommunityOut.model_validate(community)
    out.my_membership_status = "active"
    out.my_role = "admin"
    return out


@router.get("", response_model=List[CommunityOut])
async def list_communities(ctx: TenantContext = Depends(get_tenant_context)):
    communities = (
        await ctx.db.execute(
            select(Community)
            .where(Community.organization_id == ctx.organization.id, Community.is_archived == False)  # noqa: E712
            .order_by(Community.member_count.desc(), Community.name.asc())
        )
    ).scalars().all()

    my_memberships = {
        cm.community_id: cm
        for cm in (
            await ctx.db.execute(
                select(CommunityMember).where(
                    CommunityMember.organization_id == ctx.organization.id,
                    CommunityMember.user_id == ctx.user.user_id,
                )
            )
        ).scalars().all()
    }

    result: List[CommunityOut] = []
    for c in communities:
        cm = my_memberships.get(c.id)
        if c.visibility == "private" and (cm is None or cm.status != "active") and "community.manage_all" not in ctx.permissions:
            continue
        out = CommunityOut.model_validate(c)
        if cm:
            out.my_membership_status = cm.status
            out.my_role = cm.role
        result.append(out)
    return result


@router.get("/{community_id}", response_model=CommunityOut)
async def get_community(community_id: UUID, ctx: TenantContext = Depends(get_tenant_context)):
    c = await _get_community_or_404(ctx.db, ctx, community_id)
    cm = (
        await ctx.db.execute(
            select(CommunityMember).where(
                CommunityMember.community_id == c.id,
                CommunityMember.user_id == ctx.user.user_id,
            )
        )
    ).scalar_one_or_none()
    if c.visibility == "private" and (cm is None or cm.status != "active") and "community.manage_all" not in ctx.permissions:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Private community access denied.")
    out = CommunityOut.model_validate(c)
    if cm:
        out.my_membership_status = cm.status
        out.my_role = cm.role
    return out


@router.patch("/{community_id}", response_model=CommunityOut)
async def update_community(
    community_id: UUID,
    payload: CommunityUpdate,
    ctx: TenantContext = Depends(get_tenant_context),
):
    c = await _get_community_or_404(ctx.db, ctx, community_id)
    if not await _is_community_mod(ctx.db, ctx, c.id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Community admin/moderator required.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(c, k, v)
    await ctx.db.flush()
    return CommunityOut.model_validate(c)


@router.post("/{community_id}/join")
async def join_community(community_id: UUID, ctx: TenantContext = Depends(get_tenant_context)):
    c = await _get_community_or_404(ctx.db, ctx, community_id)
    existing = (
        await ctx.db.execute(
            select(CommunityMember).where(
                CommunityMember.community_id == c.id,
                CommunityMember.user_id == ctx.user.user_id,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        if existing.status == "banned":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You are banned from this community.")
        return {"status": existing.status, "role": existing.role}

    if c.join_policy == "invite_only":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This community is invite-only.")

    mem_status = "active" if c.join_policy == "open" else "pending"
    ctx.db.add(
        CommunityMember(
            organization_id=ctx.organization.id,
            community_id=c.id,
            user_id=ctx.user.user_id,
            role="member",
            status=mem_status,
        )
    )
    if mem_status == "active":
        c.member_count += 1
        channel = (
            await ctx.db.execute(
                select(Conversation).where(
                    Conversation.community_id == c.id,
                    Conversation.conversation_type == "community_channel",
                )
            )
        ).scalar_one_or_none()
        if channel:
            ctx.db.add(
                ConversationMember(
                    organization_id=ctx.organization.id,
                    conversation_id=channel.id,
                    user_id=ctx.user.user_id,
                    role="member",
                )
            )
    await ctx.db.flush()
    return {"status": mem_status, "role": "member"}


@router.post("/{community_id}/leave")
async def leave_community(community_id: UUID, ctx: TenantContext = Depends(get_tenant_context)):
    c = await _get_community_or_404(ctx.db, ctx, community_id)
    existing = (
        await ctx.db.execute(
            select(CommunityMember).where(
                CommunityMember.community_id == c.id,
                CommunityMember.user_id == ctx.user.user_id,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        if existing.status == "active":
            c.member_count = max(0, c.member_count - 1)
        await ctx.db.delete(existing)
    return {"left": True}


@router.get("/{community_id}/members", response_model=List[CommunityMemberOut])
async def list_community_members(community_id: UUID, ctx: TenantContext = Depends(get_tenant_context)):
    c = await _get_community_or_404(ctx.db, ctx, community_id)
    if c.visibility == "private" and not await _is_community_mod(ctx.db, ctx, c.id):
        me = (
            await ctx.db.execute(
                select(CommunityMember).where(
                    CommunityMember.community_id == c.id,
                    CommunityMember.user_id == ctx.user.user_id,
                    CommunityMember.status == "active",
                )
            )
        ).scalar_one_or_none()
        if me is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")

    rows = (
        await ctx.db.execute(
            select(CommunityMember, UserProfile)
            .join(UserProfile, UserProfile.id == CommunityMember.user_id)
            .where(CommunityMember.community_id == c.id)
            .order_by(CommunityMember.joined_at.asc())
        )
    ).all()
    return [
        CommunityMemberOut(
            id=cm.id,
            community_id=cm.community_id,
            user_id=cm.user_id,
            full_name=u.full_name,
            avatar_url=u.avatar_url,
            designation=u.designation,
            role=cm.role,
            status=cm.status,
            joined_at=cm.joined_at,
        )
        for cm, u in rows
    ]


@router.patch("/{community_id}/members/{target_user_id}", response_model=CommunityMemberOut)
async def update_community_member(
    community_id: UUID,
    target_user_id: UUID,
    payload: CommunityMemberUpdate,
    ctx: TenantContext = Depends(get_tenant_context),
):
    c = await _get_community_or_404(ctx.db, ctx, community_id)
    if not await _is_community_mod(ctx.db, ctx, c.id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Community admin/moderator required.")

    cm = (
        await ctx.db.execute(
            select(CommunityMember).where(
                CommunityMember.community_id == c.id,
                CommunityMember.user_id == target_user_id,
            )
        )
    ).scalar_one_or_none()
    if cm is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Community member not found.")

    prev_status = cm.status
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(cm, k, v)
    if prev_status != "active" and cm.status == "active":
        c.member_count += 1
        ctx.db.add(
            Notification(
                organization_id=ctx.organization.id,
                recipient_id=target_user_id,
                actor_id=ctx.user.user_id,
                notification_type="join_approved",
                title=f"Approved to join {c.name}",
                body="Your request to join the community has been approved.",
                entity_type="community",
                entity_id=c.id,
            )
        )
    elif prev_status == "active" and cm.status != "active":
        c.member_count = max(0, c.member_count - 1)

    await ctx.db.flush()
    u = (await ctx.db.execute(select(UserProfile).where(UserProfile.id == target_user_id))).scalar_one()
    return CommunityMemberOut(
        id=cm.id,
        community_id=cm.community_id,
        user_id=cm.user_id,
        full_name=u.full_name,
        avatar_url=u.avatar_url,
        designation=u.designation,
        role=cm.role,
        status=cm.status,
        joined_at=cm.joined_at,
    )


@router.post("/{community_id}/invitations", status_code=status.HTTP_201_CREATED)
async def invite_to_community(
    community_id: UUID,
    payload: CommunityInviteIn,
    ctx: TenantContext = Depends(get_tenant_context),
):
    c = await _get_community_or_404(ctx.db, ctx, community_id)
    if not await _is_community_mod(ctx.db, ctx, c.id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only moderators can invite.")

    org_mem = (
        await ctx.db.execute(
            select(OrganizationMember).where(
                OrganizationMember.organization_id == ctx.organization.id,
                OrganizationMember.user_id == payload.invitee_id,
                OrganizationMember.status == "active",
            )
        )
    ).scalar_one_or_none()
    if org_mem is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invitee must belong to this organization.")

    inv = CommunityInvitation(
        organization_id=ctx.organization.id,
        community_id=c.id,
        inviter_id=ctx.user.user_id,
        invitee_id=payload.invitee_id,
    )
    ctx.db.add(inv)
    ctx.db.add(
        Notification(
            organization_id=ctx.organization.id,
            recipient_id=payload.invitee_id,
            actor_id=ctx.user.user_id,
            notification_type="community_invite",
            title=f"Invited to {c.name}",
            body=f"{ctx.user.profile.full_name} invited you to join {c.name}.",
            entity_type="community",
            entity_id=c.id,
        )
    )
    await ctx.db.flush()
    return {"invitation_id": str(inv.id), "status": inv.status}


@router.post("/invitations/{invite_id}/respond")
async def respond_community_invitation(
    invite_id: UUID,
    accept: bool = True,
    ctx: TenantContext = Depends(get_tenant_context),
):
    inv = (
        await ctx.db.execute(
            select(CommunityInvitation).where(
                CommunityInvitation.id == invite_id,
                CommunityInvitation.organization_id == ctx.organization.id,
                CommunityInvitation.invitee_id == ctx.user.user_id,
                CommunityInvitation.status == "pending",
            )
        )
    ).scalar_one_or_none()
    if inv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitation not found.")

    inv.status = "accepted" if accept else "declined"
    inv.responded_at = datetime.now(timezone.utc)
    if accept:
        c = await _get_community_or_404(ctx.db, ctx, inv.community_id)
        existing = (
            await ctx.db.execute(
                select(CommunityMember).where(
                    CommunityMember.community_id == c.id,
                    CommunityMember.user_id == ctx.user.user_id,
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            ctx.db.add(
                CommunityMember(
                    organization_id=ctx.organization.id,
                    community_id=c.id,
                    user_id=ctx.user.user_id,
                    role="member",
                    status="active",
                )
            )
            c.member_count += 1
    await ctx.db.flush()
    return {"status": inv.status}
