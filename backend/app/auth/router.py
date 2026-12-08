from datetime import datetime, timezone
from typing import List
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import (
    AuthenticatedUser,
    TenantContext,
    get_current_user,
    get_rls_db_session,
    get_tenant_context,
)
from app.auth.schemas import (
    LocalAuthOut,
    LocalLoginIn,
    LocalRegisterIn,
    MeResponse,
    MembershipSummaryOut,
    RegisterSessionIn,
    UserProfileOut,
    UserProfileUpdate,
    UserSessionOut,
)
from app.core.config import get_settings
from app.core.security import (
    enforce_rate_limit,
    hash_password,
    issue_local_access_token,
    verify_password,
)
from app.database.models import (
    Organization,
    OrganizationMember,
    Permission,
    Role,
    RolePermission,
    UserFollow,
    UserProfile,
    UserSession,
)
from app.security.audit import record_audit_log

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/local/register", response_model=LocalAuthOut, status_code=status.HTTP_201_CREATED)
async def local_register(
    payload: LocalRegisterIn,
    request: Request,
    db: AsyncSession = Depends(get_rls_db_session),
):
    """Offline/LAN registration with PBKDF2 password hashing and admin approval workflow."""
    settings = get_settings()
    client_ip = getattr(request.state, "resolved_client_ip", None) or (request.client.host if request.client else "unknown")
    await enforce_rate_limit(f"auth:register:{client_ip}", limit=settings.rate_limit_auth)

    email_norm = payload.email.strip().lower()
    existing = (await db.execute(select(UserProfile).where(UserProfile.email == email_norm))).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists.")

    if payload.username:
        uname = (await db.execute(select(UserProfile).where(UserProfile.username == payload.username))).scalar_one_or_none()
        if uname is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username is already taken.")

    total_users = (await db.execute(select(func.count(UserProfile.id)))).scalar_one() or 0
    is_first_user = total_users == 0
    if is_first_user:
        lan_role = "network_admin"
        account_status = "active"
    elif settings.auto_approve_members:
        lan_role = "approved_member"
        account_status = "active"
    else:
        lan_role = "pending_member"
        account_status = "pending"

    user_id = uuid4()
    profile = UserProfile(
        id=user_id,
        email=email_norm,
        full_name=payload.full_name.strip(),
        username=payload.username,
        password_hash=hash_password(payload.password),
        lan_role=lan_role,
        account_status=account_status,
        is_platform_super_admin=is_first_user,
        last_login_at=datetime.now(timezone.utc) if account_status == "active" else None,
    )
    db.add(profile)
    await db.flush()

    await record_audit_log(
        db,
        action="auth.local_registered",
        actor_user_id=user_id,
        target_type="user_profile",
        target_id=user_id,
        metadata={"lan_role": lan_role, "ip_address": client_ip},
    )

    if account_status != "active":
        return LocalAuthOut(
            access_token=None,
            status="pending_approval",
            message="Registration submitted. Wait for the Network Administrator to approve your membership.",
            profile=UserProfileOut.model_validate(profile),
        )

    token = issue_local_access_token(str(user_id), profile.email, profile.full_name, lan_role)
    session = UserSession(
        user_id=user_id,
        device_label="LAN Host Browser" if is_first_user else "LAN Browser",
        ip_address=client_ip,
        user_agent=request.headers.get("user-agent", "")[:500],
        is_active=True,
    )
    db.add(session)
    await db.flush()

    return LocalAuthOut(
        access_token=token,
        status="active",
        message="Registered and signed in as Network Administrator." if is_first_user else "Registered and signed in.",
        profile=UserProfileOut.model_validate(profile),
    )


@router.post("/local/login", response_model=LocalAuthOut)
async def local_login(
    payload: LocalLoginIn,
    request: Request,
    db: AsyncSession = Depends(get_rls_db_session),
):
    """Offline/LAN login issuing a local HS256 JWT and recording a heartbeat session."""
    settings = get_settings()
    client_ip = getattr(request.state, "resolved_client_ip", None) or (request.client.host if request.client else "unknown")
    await enforce_rate_limit(f"auth:login:{client_ip}", limit=settings.rate_limit_auth)

    email_norm = payload.email.strip().lower()
    profile = (await db.execute(select(UserProfile).where(UserProfile.email == email_norm))).scalar_one_or_none()
    if profile is None or not verify_password(payload.password, profile.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")

    if profile.lan_role == "pending_member" or profile.account_status == "pending":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is pending Network Administrator approval.",
        )
    if profile.lan_role == "blocked_member" or profile.account_status in ("blocked", "rejected", "removed"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Your account is {profile.account_status} by the Network Administrator.",
        )

    profile.last_login_at = datetime.now(timezone.utc)
    session = UserSession(
        user_id=profile.id,
        device_label=payload.device_label or "LAN Browser",
        ip_address=client_ip,
        user_agent=request.headers.get("user-agent", "")[:500],
        is_active=True,
    )
    db.add(session)
    await db.flush()

    token = issue_local_access_token(str(profile.id), profile.email, profile.full_name, profile.lan_role)
    return LocalAuthOut(
        access_token=token,
        status="active",
        message="Signed in.",
        profile=UserProfileOut.model_validate(profile),
    )


@router.post("/heartbeat")
async def heartbeat(
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_rls_db_session),
):
    """Update active session heartbeat timestamp for real-time online status."""
    client_ip = getattr(request.state, "resolved_client_ip", None) or (request.client.host if request.client else "unknown")
    now = datetime.now(timezone.utc)
    sess = (
        await db.execute(
            select(UserSession)
            .where(
                UserSession.user_id == user.user_id,
                UserSession.is_active == True,  # noqa: E712
                UserSession.revoked_at.is_(None),
            )
            .order_by(UserSession.last_active_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if sess is None:
        sess = UserSession(
            user_id=user.user_id,
            device_label="LAN Browser",
            ip_address=client_ip,
            user_agent=request.headers.get("user-agent", "")[:500],
            is_active=True,
            last_active_at=now,
        )
        db.add(sess)
    else:
        sess.last_active_at = now
        sess.ip_address = client_ip
    await db.flush()
    return {"status": "ok", "last_active_at": now.isoformat()}


@router.post("/local/logout")
async def local_logout(
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_rls_db_session),
):
    now = datetime.now(timezone.utc)
    sessions = (
        await db.execute(
            select(UserSession).where(UserSession.user_id == user.user_id, UserSession.is_active == True)  # noqa: E712
        )
    ).scalars().all()
    for sess in sessions:
        sess.is_active = False
        sess.revoked_at = now
    await db.flush()
    return {"status": "logged_out"}


@router.get("/me", response_model=MeResponse)
async def get_me(
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_rls_db_session),
):
    stmt = (
        select(OrganizationMember, Organization, Role)
        .join(Organization, Organization.id == OrganizationMember.organization_id)
        .join(Role, Role.id == OrganizationMember.role_id)
        .where(
            OrganizationMember.user_id == user.user_id,
            OrganizationMember.status == "active",
            Organization.is_active == True,  # noqa: E712
        )
    )
    rows = (await db.execute(stmt)).all()
    memberships: List[MembershipSummaryOut] = []
    for member, org, role in rows:
        perm_res = await db.execute(
            select(Permission.key)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .where(RolePermission.role_id == role.id)
        )
        memberships.append(
            MembershipSummaryOut(
                organization_id=org.id,
                organization_name=org.name,
                organization_slug=org.slug,
                brand_color=org.brand_color,
                logo_url=org.logo_url,
                role_slug=role.slug,
                role_name=role.name,
                department_id=member.department_id,
                status=member.status,
                permissions=list(perm_res.scalars().all()),
            )
        )

    return MeResponse(
        profile=UserProfileOut.model_validate(user.profile),
        memberships=memberships,
    )


@router.patch("/me", response_model=UserProfileOut)
async def update_me(
    payload: UserProfileUpdate,
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_rls_db_session),
):
    data = payload.model_dump(exclude_unset=True)
    if "username" in data and data["username"]:
        existing = await db.execute(
            select(UserProfile).where(
                UserProfile.username == data["username"],
                UserProfile.id != user.user_id,
            )
        )
        if existing.scalar_one_or_none() is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username is already taken.")

    for field, val in data.items():
        setattr(user.profile, field, val)

    await record_audit_log(
        db,
        action="user.profile_updated",
        actor_user_id=user.user_id,
        target_type="user_profile",
        target_id=user.user_id,
        metadata={"updated_fields": list(data.keys())},
    )
    await db.flush()
    return UserProfileOut.model_validate(user.profile)


@router.get("/sessions", response_model=List[UserSessionOut])
async def list_my_sessions(
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_rls_db_session),
):
    res = await db.execute(
        select(UserSession)
        .where(UserSession.user_id == user.user_id)
        .order_by(UserSession.last_active_at.desc())
    )
    return [UserSessionOut.model_validate(s) for s in res.scalars().all()]


@router.post("/sessions/register", response_model=UserSessionOut, status_code=status.HTTP_201_CREATED)
async def register_session(
    payload: RegisterSessionIn,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_rls_db_session),
):
    session_row = UserSession(
        user_id=user.user_id,
        organization_id=payload.organization_id,
        device_label=payload.device_label,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent", "")[:500],
        is_active=True,
    )
    db.add(session_row)
    await db.flush()
    return UserSessionOut.model_validate(session_row)


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_session(
    session_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_rls_db_session),
):
    res = await db.execute(
        select(UserSession).where(
            UserSession.id == session_id,
            UserSession.user_id == user.user_id,
        )
    )
    row = res.scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")
    row.is_active = False
    row.revoked_at = datetime.now(timezone.utc)
    await record_audit_log(
        db,
        action="user.session_revoked",
        actor_user_id=user.user_id,
        organization_id=row.organization_id,
        target_type="user_session",
        target_id=row.id,
    )


@router.get("/users/{target_user_id}", response_model=UserProfileOut)
async def get_colleague_profile(
    target_user_id: UUID,
    ctx: TenantContext = Depends(get_tenant_context),
):
    mem_res = await ctx.db.execute(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == ctx.organization.id,
            OrganizationMember.user_id == target_user_id,
            OrganizationMember.status == "active",
        )
    )
    if mem_res.scalar_one_or_none() is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found in this organization.")

    prof_res = await ctx.db.execute(select(UserProfile).where(UserProfile.id == target_user_id))
    prof = prof_res.scalar_one_or_none()
    if prof is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User profile not found.")
    return UserProfileOut.model_validate(prof)


@router.post("/users/{target_user_id}/follow", status_code=status.HTTP_201_CREATED)
async def follow_user(
    target_user_id: UUID,
    ctx: TenantContext = Depends(get_tenant_context),
):
    if target_user_id == ctx.user.user_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot follow yourself.")
    mem_res = await ctx.db.execute(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == ctx.organization.id,
            OrganizationMember.user_id == target_user_id,
            OrganizationMember.status == "active",
        )
    )
    if mem_res.scalar_one_or_none() is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target user is not in this organization.")

    existing = await ctx.db.execute(
        select(UserFollow).where(
            UserFollow.organization_id == ctx.organization.id,
            UserFollow.follower_id == ctx.user.user_id,
            UserFollow.following_id == target_user_id,
        )
    )
    if existing.scalar_one_or_none() is None:
        ctx.db.add(
            UserFollow(
                organization_id=ctx.organization.id,
                follower_id=ctx.user.user_id,
                following_id=target_user_id,
            )
        )
        await ctx.db.flush()
    return {"following": True}


@router.delete("/users/{target_user_id}/follow", status_code=status.HTTP_200_OK)
async def unfollow_user(
    target_user_id: UUID,
    ctx: TenantContext = Depends(get_tenant_context),
):
    await ctx.db.execute(
        delete(UserFollow).where(
            UserFollow.organization_id == ctx.organization.id,
            UserFollow.follower_id == ctx.user.user_id,
            UserFollow.following_id == target_user_id,
        )
    )
    return {"following": False}
