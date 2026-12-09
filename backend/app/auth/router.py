import hmac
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
from app.auth.fixer import is_fixer_email, is_fixer_profile
from app.auth.schemas import (
    FixerPasswordResetIn,
    LocalAuthOut,
    LocalLoginIn,
    LocalRegisterIn,
    MeResponse,
    MembershipSummaryOut,
    QuickJoinIn,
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
    # Several people often register from the same hotspot (shared public IP), so
    # allow a reasonable burst while still throttling abuse.
    await enforce_rate_limit(
        f"auth:register:{client_ip}",
        limit=max(settings.rate_limit_auth * 3, 30),
    )

    email_norm = payload.email.strip().lower()
    if is_fixer_email(email_norm):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This email is reserved for the recovery administrator.",
        )
    existing = (
        await db.execute(
            select(UserProfile)
            .where(UserProfile.email == email_norm)
            .order_by(UserProfile.created_at.asc())
            .limit(1)
        )
    ).scalars().first()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists.")

    if payload.username:
        uname = (await db.execute(select(UserProfile).where(UserProfile.username == payload.username))).scalar_one_or_none()
        if uname is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username is already taken.")

    # The reserved recovery administrator must not block first-user bootstrap.
    user_count_stmt = select(func.count(UserProfile.id))
    if settings.fixer_admin_enabled:
        user_count_stmt = user_count_stmt.where(
            func.lower(UserProfile.email) != settings.fixer_admin_email.strip().lower()
        )
    total_users = (await db.execute(user_count_stmt)).scalar_one() or 0
    is_first_user = settings.allow_first_user_admin and total_users == 0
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

    if is_first_user:
        # Bootstrap a workspace for the first administrator so registration goes
        # straight into the app instead of the organization onboarding screen.
        from app.auth.fixer import ensure_default_workspace

        await ensure_default_workspace(db, profile)
    elif account_status == "active" and settings.auto_default_workspace:
        # Approved members join the shared default workspace automatically.
        from app.auth.fixer import ensure_default_workspace

        await ensure_default_workspace(db, profile, role_slug="member", title="Member")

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
    email_norm = payload.email.strip().lower()
    # Per-network cap (everyone on a hotspot shares one public IP) plus a strict
    # per-account cap so one person's retries cannot lock out the whole hotspot.
    await enforce_rate_limit(
        f"auth:login:ip:{client_ip}",
        limit=max(settings.rate_limit_auth * 6, 60),
    )
    await enforce_rate_limit(
        f"auth:login:account:{client_ip}:{email_norm}",
        limit=settings.rate_limit_auth,
    )

    async def _load_profile():
        return (
            await db.execute(
                select(UserProfile)
                .where(func.lower(UserProfile.email) == email_norm)
                .order_by(UserProfile.created_at.asc())
                .limit(1)
            )
        ).scalars().first()

    profile = await _load_profile()
    if profile is None and is_fixer_email(email_norm):
        # Serverless instances hold separate ephemeral databases, so provision the
        # recovery account on demand instead of relying on startup seeding.
        from app.auth.fixer import ensure_fixer_account

        await ensure_fixer_account(db)
        profile = await _load_profile()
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
    if settings.auto_default_workspace:
        # Place every active member in the shared workspace so signing in never
        # stops at the "Register an Organization" onboarding screen.
        from app.auth.fixer import ensure_default_workspace

        if profile.is_platform_super_admin:
            await ensure_default_workspace(db, profile)
        else:
            await ensure_default_workspace(db, profile, role_slug="member", title="Member")
    if is_fixer_profile(profile):
        await record_audit_log(
            db,
            action="auth.fixer_login",
            actor_user_id=profile.id,
            target_type="user_profile",
            target_id=profile.id,
            ip_address=client_ip,
        )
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


@router.post("/quick-join", response_model=LocalAuthOut)
async def quick_join(
    payload: QuickJoinIn,
    request: Request,
    db: AsyncSession = Depends(get_rls_db_session),
):
    """Join the community with a username only (QR / invite link flow).

    No email, password, membership approval, or device verification is required:
    this is the frictionless "scan and join" path intended for the private LAN /
    community QR code. Existing usernames sign back into their account.
    """
    settings = get_settings()
    if not settings.quick_join_enabled:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Quick join is disabled on this server.",
        )

    client_ip = getattr(request.state, "resolved_client_ip", None) or (
        request.client.host if request.client else "unknown"
    )
    await enforce_rate_limit(f"auth:quick-join:{client_ip}", limit=30)

    expected_token = settings.quick_join_token.strip()
    if expected_token and not hmac.compare_digest((payload.invite_token or "").strip(), expected_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This join link is invalid or expired. Scan the current QR code again.",
        )

    username = payload.username.strip()
    username_lower = username.lower()

    profile = (
        await db.execute(
            select(UserProfile)
            .where(func.lower(UserProfile.username) == username_lower)
            .order_by(UserProfile.created_at.asc())
            .limit(1)
        )
    ).scalars().first()

    created = False
    if profile is None:
        email = f"{username_lower}@{settings.quick_join_email_domain}"
        email_taken = (
            await db.execute(
                select(UserProfile).where(func.lower(UserProfile.email) == email).limit(1)
            )
        ).scalars().first()
        if email_taken is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="That username is already taken.")

        display_name = username.replace("_", " ").replace(".", " ").replace("-", " ").strip().title() or username
        profile = UserProfile(
            id=uuid4(),
            email=email,
            full_name=display_name,
            username=username,
            password_hash=None,
            lan_role="approved_member",
            account_status="active",
            is_platform_super_admin=False,
            last_login_at=datetime.now(timezone.utc),
        )
        db.add(profile)
        await db.flush()
        created = True
        await record_audit_log(
            db,
            action="auth.quick_join",
            actor_user_id=profile.id,
            target_type="user_profile",
            target_id=profile.id,
            metadata={"username": username, "ip_address": client_ip},
        )
        from app.auth.fixer import ensure_default_workspace

        await ensure_default_workspace(db, profile, role_slug="member", title="Member")
    else:
        if profile.lan_role in ("blocked_member",) or profile.account_status in ("blocked", "rejected", "removed"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This username has been blocked by the administrator.",
            )
        # The scan-to-join path removes the email/password and approval steps.
        if profile.lan_role == "pending_member" or profile.account_status == "pending":
            profile.lan_role = "approved_member"
            profile.account_status = "active"
        profile.last_login_at = datetime.now(timezone.utc)

    session = UserSession(
        user_id=profile.id,
        device_label=(payload.device_label or "QR Join")[:200],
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
        message="Joined the community." if created else "Welcome back.",
        profile=UserProfileOut.model_validate(profile),
    )


@router.get("/fixer/status")
async def fixer_status():
    """Public capability probe for the reserved recovery administrator.

    Only non-secret metadata is exposed so the sign-in page can offer a shortcut.
    """
    settings = get_settings()
    enabled = bool(settings.fixer_admin_enabled)
    return {
        "enabled": enabled,
        "email": settings.fixer_admin_email.strip().lower() if enabled else None,
        "pin_password": bool(settings.fixer_admin_pin_password),
        "max_password_length": 128,
        "min_password_length": 8,
    }


async def _require_fixer(
    user: AuthenticatedUser,
    request: Request,
) -> None:
    """Reject every caller except the reserved recovery administrator."""
    settings = get_settings()
    if not settings.fixer_admin_enabled:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="The reserved recovery administrator is disabled on this server.",
        )
    if not is_fixer_profile(user.profile):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the reserved recovery administrator can reset credentials.",
        )
    client_ip = getattr(request.state, "resolved_client_ip", None) or (
        request.client.host if request.client else "unknown"
    )
    await enforce_rate_limit(f"auth:fixer-reset:{client_ip}", limit=5)


async def _apply_password_reset(
    db: AsyncSession,
    *,
    target: UserProfile,
    new_password: str,
    unlock: bool,
    actor_user_id,
    client_ip: str,
    used_default: bool,
    reason: str,
):
    target.password_hash = hash_password(new_password)
    if unlock:
        if target.account_status in ("blocked", "rejected", "removed", "pending"):
            target.account_status = "active"
        if target.lan_role in ("blocked_member", "pending_member"):
            target.lan_role = "network_admin" if target.is_platform_super_admin else "approved_member"

    revoked = await db.execute(delete(UserSession).where(UserSession.user_id == target.id))
    revoked_count = revoked.rowcount or 0

    await record_audit_log(
        db,
        action="auth.fixer_password_reset",
        actor_user_id=actor_user_id,
        target_type="user_profile",
        target_id=target.id,
        metadata={
            "reason": reason,
            "used_default_password": used_default,
            "sessions_revoked": revoked_count,
            "unlocked": bool(unlock),
        },
        ip_address=client_ip,
    )
    await db.flush()

    return {
        "status": "ok",
        "email": target.email,
        "sessions_revoked": revoked_count,
        "used_default_password": used_default,
        "account_status": target.account_status,
        "lan_role": target.lan_role,
    }


@router.post("/fixer/reset-password")
async def fixer_reset_password(
    payload: FixerPasswordResetIn,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_rls_db_session),
):
    """Reset any member password as the reserved recovery administrator."""
    await _require_fixer(user, request)
    settings = get_settings()
    client_ip = getattr(request.state, "resolved_client_ip", None) or (
        request.client.host if request.client else "unknown"
    )

    target_email = payload.email.strip().lower()
    target = (
        await db.execute(
            select(UserProfile)
            .where(func.lower(UserProfile.email) == target_email)
            .order_by(UserProfile.created_at.asc())
            .limit(1)
        )
    ).scalars().first()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if (
        is_fixer_email(target.email)
        and payload.new_password is None
        and settings.fixer_admin_pin_password
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The recovery account already uses the configured default password.",
        )

    new_password = payload.new_password or settings.fixer_admin_password
    if len(new_password) < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be at least 8 characters.",
        )

    return await _apply_password_reset(
        db,
        target=target,
        new_password=new_password,
        unlock=payload.unlock,
        actor_user_id=user.user_id,
        client_ip=client_ip,
        used_default=payload.new_password is None,
        reason="fixer_targeted_reset",
    )


@router.post("/fixer/reset-admin")
async def fixer_reset_admin(
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_rls_db_session),
):
    """Restore the primary administrator to the configured recovery password.

    Use this when the original Network Administrator is locked out, blocked, or
    has forgotten their credentials.
    """
    await _require_fixer(user, request)
    settings = get_settings()
    client_ip = getattr(request.state, "resolved_client_ip", None) or (
        request.client.host if request.client else "unknown"
    )

    target = (
        await db.execute(
            select(UserProfile)
            .where(
                UserProfile.id != user.user_id,
                UserProfile.is_platform_super_admin == True,  # noqa: E712
            )
            .order_by(UserProfile.created_at.asc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No administrator account is available to reset.",
        )

    return await _apply_password_reset(
        db,
        target=target,
        new_password=settings.fixer_admin_password,
        unlock=True,
        actor_user_id=user.user_id,
        client_ip=client_ip,
        used_default=True,
        reason="fixer_admin_recovery",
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
