import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import (
    AuthenticatedUser,
    TenantContext,
    get_current_user,
    get_rls_db_session,
    get_tenant_context,
    require_permission,
)
from app.database.models import (
    Department,
    Organization,
    OrganizationDomain,
    OrganizationInvitation,
    OrganizationMember,
    OrganizationSettings,
    Permission,
    Role,
    RolePermission,
    SupportAccessGrant,
    UserProfile,
)
from app.organizations.schemas import (
    CustomRoleCreate,
    DepartmentCreate,
    DepartmentOut,
    DepartmentUpdate,
    InvitationCreate,
    InvitationCreatedOut,
    MemberOut,
    MemberUpdate,
    OrganizationCreate,
    OrganizationOut,
    OrganizationSettingsOut,
    OrganizationSettingsUpdate,
    OrganizationUpdate,
    RoleOut,
    SupportGrantCreate,
    SupportGrantOut,
)
from app.security.audit import record_audit_log

router = APIRouter(prefix="/organizations", tags=["organizations"])


async def _get_system_role_by_slug(db: AsyncSession, slug: str) -> Role:
    res = await db.execute(
        select(Role).where(Role.organization_id.is_(None), Role.slug == slug)
    )
    role = res.scalar_one_or_none()
    if role is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"System role '{slug}' is missing. Run seed migrations first.",
        )
    return role


@router.post("", response_model=OrganizationOut, status_code=status.HTTP_201_CREATED)
async def create_organization(
    payload: OrganizationCreate,
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_rls_db_session),
):
    existing = await db.execute(select(Organization).where(Organization.slug == payload.slug))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Organization slug already exists.")

    org = Organization(
        name=payload.name,
        slug=payload.slug,
        org_type=payload.org_type,
        brand_color=payload.brand_color,
        description=payload.description,
        logo_url=payload.logo_url,
        created_by=user.user_id,
    )
    db.add(org)
    await db.flush()

    settings_row = OrganizationSettings(organization_id=org.id)
    db.add(settings_row)

    admin_role = await _get_system_role_by_slug(db, "org_admin")
    member = OrganizationMember(
        organization_id=org.id,
        user_id=user.user_id,
        role_id=admin_role.id,
        status="active",
        title="Organization Administrator",
    )
    db.add(member)

    await record_audit_log(
        db,
        action="organization.created",
        actor_user_id=user.user_id,
        organization_id=org.id,
        target_type="organization",
        target_id=org.id,
        metadata={"slug": org.slug},
    )
    await db.flush()
    return OrganizationOut.model_validate(org)


@router.get("", response_model=List[OrganizationOut])
async def list_my_organizations(
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_rls_db_session),
):
    res = await db.execute(
        select(Organization)
        .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
        .where(
            OrganizationMember.user_id == user.user_id,
            OrganizationMember.status == "active",
            Organization.is_active == True,  # noqa: E712
        )
        .order_by(Organization.name.asc())
    )
    return [OrganizationOut.model_validate(o) for o in res.scalars().all()]


@router.get("/current", response_model=OrganizationOut)
async def get_current_organization(ctx: TenantContext = Depends(get_tenant_context)):
    return OrganizationOut.model_validate(ctx.organization)


@router.patch("/current", response_model=OrganizationOut)
async def update_current_organization(
    payload: OrganizationUpdate,
    ctx: TenantContext = Depends(require_permission("org.manage")),
):
    data = payload.model_dump(exclude_unset=True)
    for field, val in data.items():
        setattr(ctx.organization, field, val)
    await record_audit_log(
        ctx.db,
        action="organization.updated",
        actor_user_id=ctx.user.user_id,
        organization_id=ctx.organization.id,
        target_type="organization",
        target_id=ctx.organization.id,
        metadata={"fields": list(data.keys())},
    )
    await ctx.db.flush()
    return OrganizationOut.model_validate(ctx.organization)


@router.get("/current/settings", response_model=OrganizationSettingsOut)
async def get_org_settings(ctx: TenantContext = Depends(get_tenant_context)):
    res = await ctx.db.execute(
        select(OrganizationSettings).where(OrganizationSettings.organization_id == ctx.organization.id)
    )
    row = res.scalar_one_or_none()
    if row is None:
        row = OrganizationSettings(organization_id=ctx.organization.id)
        ctx.db.add(row)
        await ctx.db.flush()
    return OrganizationSettingsOut.model_validate(row)


@router.patch("/current/settings", response_model=OrganizationSettingsOut)
async def update_org_settings(
    payload: OrganizationSettingsUpdate,
    ctx: TenantContext = Depends(require_permission("org.manage")),
):
    res = await ctx.db.execute(
        select(OrganizationSettings).where(OrganizationSettings.organization_id == ctx.organization.id)
    )
    row = res.scalar_one_or_none()
    if row is None:
        row = OrganizationSettings(organization_id=ctx.organization.id)
        ctx.db.add(row)

    data = payload.model_dump(exclude_unset=True)
    for field, val in data.items():
        setattr(row, field, val)

    await record_audit_log(
        ctx.db,
        action="organization.settings_updated",
        actor_user_id=ctx.user.user_id,
        organization_id=ctx.organization.id,
        target_type="organization_settings",
        target_id=row.id,
        metadata={"fields": list(data.keys())},
    )
    await ctx.db.flush()
    return OrganizationSettingsOut.model_validate(row)


@router.get("/current/departments", response_model=List[DepartmentOut])
async def list_departments(ctx: TenantContext = Depends(get_tenant_context)):
    res = await ctx.db.execute(
        select(Department)
        .where(Department.organization_id == ctx.organization.id)
        .order_by(Department.name.asc())
    )
    return [DepartmentOut.model_validate(d) for d in res.scalars().all()]


@router.post("/current/departments", response_model=DepartmentOut, status_code=status.HTTP_201_CREATED)
async def create_department(
    payload: DepartmentCreate,
    ctx: TenantContext = Depends(require_permission("dept.manage")),
):
    existing = await ctx.db.execute(
        select(Department).where(
            Department.organization_id == ctx.organization.id,
            Department.slug == payload.slug,
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Department slug already exists.")

    dept = Department(
        organization_id=ctx.organization.id,
        name=payload.name,
        slug=payload.slug,
        description=payload.description,
        head_user_id=payload.head_user_id,
    )
    ctx.db.add(dept)
    await ctx.db.flush()
    await record_audit_log(
        ctx.db,
        action="department.created",
        actor_user_id=ctx.user.user_id,
        organization_id=ctx.organization.id,
        target_type="department",
        target_id=dept.id,
        metadata={"slug": dept.slug},
    )
    return DepartmentOut.model_validate(dept)


@router.patch("/current/departments/{department_id}", response_model=DepartmentOut)
async def update_department(
    department_id: UUID,
    payload: DepartmentUpdate,
    ctx: TenantContext = Depends(require_permission("dept.manage")),
):
    res = await ctx.db.execute(
        select(Department).where(
            Department.id == department_id,
            Department.organization_id == ctx.organization.id,
        )
    )
    dept = res.scalar_one_or_none()
    if dept is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Department not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(dept, k, v)
    await ctx.db.flush()
    return DepartmentOut.model_validate(dept)


@router.delete("/current/departments/{department_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_department(
    department_id: UUID,
    ctx: TenantContext = Depends(require_permission("dept.manage")),
):
    res = await ctx.db.execute(
        select(Department).where(
            Department.id == department_id,
            Department.organization_id == ctx.organization.id,
        )
    )
    dept = res.scalar_one_or_none()
    if dept is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Department not found.")
    await ctx.db.delete(dept)


@router.get("/current/members", response_model=List[MemberOut])
async def list_members(ctx: TenantContext = Depends(get_tenant_context)):
    stmt = (
        select(OrganizationMember, UserProfile, Role)
        .join(UserProfile, UserProfile.id == OrganizationMember.user_id)
        .join(Role, Role.id == OrganizationMember.role_id)
        .where(OrganizationMember.organization_id == ctx.organization.id)
        .order_by(UserProfile.full_name.asc())
    )
    rows = (await ctx.db.execute(stmt)).all()
    return [
        MemberOut(
            id=m.id,
            organization_id=m.organization_id,
            user_id=m.user_id,
            email=u.email,
            full_name=u.full_name,
            avatar_url=u.avatar_url,
            designation=u.designation,
            role_id=r.id,
            role_slug=r.slug,
            role_name=r.name,
            department_id=m.department_id,
            status=m.status,
            title=m.title,
            joined_at=m.joined_at,
        )
        for m, u, r in rows
    ]


@router.patch("/current/members/{member_id}", response_model=MemberOut)
async def update_member(
    member_id: UUID,
    payload: MemberUpdate,
    ctx: TenantContext = Depends(require_permission("member.manage")),
):
    res = await ctx.db.execute(
        select(OrganizationMember).where(
            OrganizationMember.id == member_id,
            OrganizationMember.organization_id == ctx.organization.id,
        )
    )
    member = res.scalar_one_or_none()
    if member is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found.")

    data = payload.model_dump(exclude_unset=True)
    if "department_id" in data and data["department_id"] is not None:
        dept_res = await ctx.db.execute(
            select(Department).where(
                Department.id == data["department_id"],
                Department.organization_id == ctx.organization.id,
            )
        )
        if dept_res.scalar_one_or_none() is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Department does not belong to this organization.")

    if "role_id" in data and data["role_id"] is not None:
        role_res = await ctx.db.execute(
            select(Role).where(
                Role.id == data["role_id"],
                (Role.organization_id.is_(None)) | (Role.organization_id == ctx.organization.id),
            )
        )
        target_role = role_res.scalar_one_or_none()
        if target_role is None or target_role.slug == "platform_super_admin":
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid organization role.")

    for k, v in data.items():
        setattr(member, k, v)

    await record_audit_log(
        ctx.db,
        action="member.updated",
        actor_user_id=ctx.user.user_id,
        organization_id=ctx.organization.id,
        target_type="organization_member",
        target_id=member.id,
        metadata={"fields": list(data.keys())},
    )
    await ctx.db.flush()

    u = (await ctx.db.execute(select(UserProfile).where(UserProfile.id == member.user_id))).scalar_one()
    r = (await ctx.db.execute(select(Role).where(Role.id == member.role_id))).scalar_one()
    return MemberOut(
        id=member.id,
        organization_id=member.organization_id,
        user_id=member.user_id,
        email=u.email,
        full_name=u.full_name,
        avatar_url=u.avatar_url,
        designation=u.designation,
        role_id=r.id,
        role_slug=r.slug,
        role_name=r.name,
        department_id=member.department_id,
        status=member.status,
        title=member.title,
        joined_at=member.joined_at,
    )


@router.post("/current/invitations", response_model=InvitationCreatedOut, status_code=status.HTTP_201_CREATED)
async def create_invitation(
    payload: InvitationCreate,
    ctx: TenantContext = Depends(require_permission("member.manage")),
):
    role_res = await ctx.db.execute(
        select(Role).where(
            Role.slug == payload.role_slug,
            (Role.organization_id.is_(None)) | (Role.organization_id == ctx.organization.id),
        )
    )
    role = role_res.scalar_one_or_none()
    if role is None or role.slug == "platform_super_admin":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid invitation role.")

    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    expires_at = datetime.now(timezone.utc) + timedelta(hours=payload.expires_hours)

    inv = OrganizationInvitation(
        organization_id=ctx.organization.id,
        email=payload.email.lower(),
        role_id=role.id,
        department_id=payload.department_id,
        invited_by=ctx.user.user_id,
        token_hash=token_hash,
        status="pending",
        expires_at=expires_at,
    )
    ctx.db.add(inv)
    await ctx.db.flush()
    await record_audit_log(
        ctx.db,
        action="organization.invitation_created",
        actor_user_id=ctx.user.user_id,
        organization_id=ctx.organization.id,
        target_type="organization_invitation",
        target_id=inv.id,
        metadata={"role_slug": role.slug},
    )
    return InvitationCreatedOut(
        id=inv.id,
        email=inv.email,
        status=inv.status,
        expires_at=inv.expires_at,
        invite_token=raw_token,
    )


@router.post("/invitations/accept", response_model=OrganizationOut)
async def accept_invitation(
    token: str,
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_rls_db_session),
):
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    res = await db.execute(
        select(OrganizationInvitation).where(
            OrganizationInvitation.token_hash == token_hash,
            OrganizationInvitation.status == "pending",
        )
    )
    inv = res.scalar_one_or_none()
    if inv is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invitation is invalid or expired.")
    expires_at = inv.expires_at.replace(tzinfo=timezone.utc) if inv.expires_at.tzinfo is None else inv.expires_at
    if expires_at < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invitation is invalid or expired.")

    if inv.email.lower() != user.email.lower():
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invitation email does not match authenticated user.")

    existing_mem = await db.execute(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == inv.organization_id,
            OrganizationMember.user_id == user.user_id,
        )
    )
    if existing_mem.scalar_one_or_none() is None:
        db.add(
            OrganizationMember(
                organization_id=inv.organization_id,
                user_id=user.user_id,
                role_id=inv.role_id,
                department_id=inv.department_id,
                status="active",
            )
        )
    inv.status = "accepted"
    inv.accepted_at = datetime.now(timezone.utc)

    org = (await db.execute(select(Organization).where(Organization.id == inv.organization_id))).scalar_one()
    await record_audit_log(
        db,
        action="organization.invitation_accepted",
        actor_user_id=user.user_id,
        organization_id=org.id,
        target_type="organization_invitation",
        target_id=inv.id,
    )
    await db.flush()
    return OrganizationOut.model_validate(org)


@router.get("/current/roles", response_model=List[RoleOut])
async def list_roles(ctx: TenantContext = Depends(get_tenant_context)):
    res = await ctx.db.execute(
        select(Role)
        .where(
            ((Role.organization_id.is_(None)) & (Role.slug != "platform_super_admin"))
            | (Role.organization_id == ctx.organization.id)
        )
        .order_by(Role.priority.asc())
    )
    roles = res.scalars().all()
    out: List[RoleOut] = []
    for r in roles:
        perms = (
            await ctx.db.execute(
                select(Permission.key)
                .join(RolePermission, RolePermission.permission_id == Permission.id)
                .where(RolePermission.role_id == r.id)
            )
        ).scalars().all()
        out.append(
            RoleOut(
                id=r.id,
                organization_id=r.organization_id,
                name=r.name,
                slug=r.slug,
                description=r.description,
                is_system=r.is_system,
                priority=r.priority,
                permissions=list(perms),
            )
        )
    return out


@router.post("/current/roles", response_model=RoleOut, status_code=status.HTTP_201_CREATED)
async def create_custom_role(
    payload: CustomRoleCreate,
    ctx: TenantContext = Depends(require_permission("role.manage")),
):
    existing = await ctx.db.execute(
        select(Role).where(Role.organization_id == ctx.organization.id, Role.slug == payload.slug)
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Role slug already exists.")

    role = Role(
        organization_id=ctx.organization.id,
        name=payload.name,
        slug=payload.slug,
        description=payload.description,
        is_system=False,
        priority=60,
    )
    ctx.db.add(role)
    await ctx.db.flush()

    if payload.permission_keys:
        perms = (
            await ctx.db.execute(select(Permission).where(Permission.key.in_(payload.permission_keys)))
        ).scalars().all()
        for p in perms:
            ctx.db.add(RolePermission(role_id=role.id, permission_id=p.id))
        await ctx.db.flush()

    return RoleOut(
        id=role.id,
        organization_id=role.organization_id,
        name=role.name,
        slug=role.slug,
        description=role.description,
        is_system=role.is_system,
        priority=role.priority,
        permissions=payload.permission_keys,
    )


@router.post("/current/support-grants", response_model=SupportGrantOut, status_code=status.HTTP_201_CREATED)
async def create_support_grant(
    payload: SupportGrantCreate,
    ctx: TenantContext = Depends(require_permission("org.manage")),
):
    admin_res = await ctx.db.execute(
        select(UserProfile).where(
            UserProfile.id == payload.super_admin_user_id,
            UserProfile.is_platform_super_admin == True,  # noqa: E712
        )
    )
    if admin_res.scalar_one_or_none() is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target user is not a Platform Super Admin.")

    grant = SupportAccessGrant(
        organization_id=ctx.organization.id,
        super_admin_user_id=payload.super_admin_user_id,
        granted_by=ctx.user.user_id,
        reason=payload.reason,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=payload.duration_hours),
    )
    ctx.db.add(grant)
    await ctx.db.flush()
    await record_audit_log(
        ctx.db,
        action="security.support_grant_created",
        actor_user_id=ctx.user.user_id,
        organization_id=ctx.organization.id,
        target_type="support_access_grant",
        target_id=grant.id,
        metadata={"duration_hours": payload.duration_hours},
    )
    return SupportGrantOut.model_validate(grant)


@router.delete("/current/support-grants/{grant_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_support_grant(
    grant_id: UUID,
    ctx: TenantContext = Depends(require_permission("org.manage")),
):
    res = await ctx.db.execute(
        select(SupportAccessGrant).where(
            SupportAccessGrant.id == grant_id,
            SupportAccessGrant.organization_id == ctx.organization.id,
        )
    )
    grant = res.scalar_one_or_none()
    if grant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Support grant not found.")
    grant.revoked_at = datetime.now(timezone.utc)
    await record_audit_log(
        ctx.db,
        action="security.support_grant_revoked",
        actor_user_id=ctx.user.user_id,
        organization_id=ctx.organization.id,
        target_type="support_access_grant",
        target_id=grant.id,
    )
