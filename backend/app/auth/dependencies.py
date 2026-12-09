from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, AsyncGenerator, Dict, Optional, Set
from uuid import UUID

from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.fixer import is_fixer_email
from app.core.config import get_settings
from app.core.security import enforce_rate_limit, jwt_verifier
from app.database.models import (
    AuthorizedDevice,
    Organization,
    OrganizationMember,
    Permission,
    Role,
    RolePermission,
    UserProfile,
)
from app.database.session import apply_rls_context, get_session_factory
from app.security.audit import record_audit_log

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class AuthenticatedUser:
    user_id: UUID
    email: str
    claims: Dict[str, Any]
    profile: UserProfile


@dataclass
class TenantContext:
    user: AuthenticatedUser
    organization: Organization
    member: OrganizationMember
    role: Role
    permissions: Set[str]
    db: AsyncSession


async def get_rls_db_session() -> AsyncGenerator[AsyncSession, None]:
    factory = get_session_factory()
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def get_current_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    x_device_id: Optional[str] = Header(default=None, alias="X-Device-Id"),
    x_device_name: Optional[str] = Header(default=None, alias="X-Device-Name"),
    db: AsyncSession = Depends(get_rls_db_session),
) -> AuthenticatedUser:
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer authentication token.",
        )

    settings = get_settings()
    client_ip = request.client.host if request.client else "unknown"
    await enforce_rate_limit(f"api:ip:{client_ip}", limit=settings.rate_limit_default)

    claims = await jwt_verifier.verify_token(credentials.credentials)
    try:
        user_id = UUID(str(claims["sub"]))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid subject UUID in token.") from exc

    # Bind RLS transaction context immediately after verifying JWT
    await apply_rls_context(db, str(user_id), claims)

    result = await db.execute(select(UserProfile).where(UserProfile.id == user_id))
    profile = result.scalar_one_or_none()
    email = str(claims.get("email") or "")

    if profile is None:
        if is_fixer_email(email):
            # Serverless instances keep separate ephemeral databases, so a token
            # minted by one instance may reach another before it provisions the
            # recovery account. Provision it on demand and adopt its stable id.
            from app.auth.fixer import ensure_fixer_account

            profile = await ensure_fixer_account(db)
            if profile is None:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="The reserved recovery administrator is disabled on this server.",
                )
            user_id = profile.id
            await apply_rls_context(db, str(user_id), claims)
            await db.flush()
        else:
            meta = claims.get("user_metadata") or {}
            full_name = str(meta.get("full_name") or meta.get("name") or email.split("@")[0] or "User")
            profile = UserProfile(
                id=user_id,
                email=email or f"{user_id}@unknown.local",
                full_name=full_name,
                last_login_at=datetime.now(timezone.utc),
            )
            db.add(profile)
            await db.flush()
    else:
        if profile.account_status != "active":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"User account is {profile.account_status}.",
            )
        if profile.lan_role == "pending_member":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your membership is pending Network Administrator approval.",
            )
        if profile.lan_role == "blocked_member":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your account has been blocked by the Network Administrator.",
            )
        profile.last_login_at = datetime.now(timezone.utc)

    # Device authorization validation (never trust client-supplied IP)
    resolved_ip = getattr(request.state, "resolved_client_ip", None) or (request.client.host if request.client else "unknown")
    if settings.require_device_approval and not x_device_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Device registration identifier (X-Device-Id) is required.",
        )

    if x_device_id:
        clean_dev_id = x_device_id.strip()[:128]

        async def _load_device():
            return (
                await db.execute(
                    select(AuthorizedDevice).where(
                        AuthorizedDevice.user_id == user_id,
                        AuthorizedDevice.device_identifier == clean_dev_id,
                    )
                )
            ).scalar_one_or_none()

        dev = await _load_device()
        ua = request.headers.get("user-agent", "")[:500]
        dev_type = "mobile" if "Mobile" in ua or "Android" in ua or "iPhone" in ua else "desktop"
        if dev is None:
            initial_status = (
                "approved"
                if (profile.lan_role == "network_admin" or profile.is_platform_super_admin or settings.auto_approve_devices)
                else "pending"
            )
            dev = AuthorizedDevice(
                user_id=user_id,
                device_identifier=clean_dev_id,
                device_name=(x_device_name or ("Mobile Browser" if dev_type == "mobile" else "Desktop Browser"))[:200],
                device_type=dev_type,
                user_agent=ua,
                last_ip_address=resolved_ip,
                status=initial_status,
                approved_at=datetime.now(timezone.utc) if initial_status == "approved" else None,
            )
            try:
                # Savepoint keeps the surrounding transaction (and RLS context)
                # intact when a concurrent request inserts the same device first.
                async with db.begin_nested():
                    db.add(dev)
            except IntegrityError:
                dev = await _load_device()

        if dev is not None:
            dev.last_seen_at = datetime.now(timezone.utc)
            dev.last_ip_address = resolved_ip
            if ua:
                dev.user_agent = ua

            if dev.status in ("blocked", "revoked"):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"This device has been {dev.status} by the Network Administrator.",
                )
            # Allow device status check & registration endpoints even while pending, block protected actions if require_device_approval
            if (
                dev.status == "pending"
                and settings.require_device_approval
                and not request.url.path.endswith("/network/devices/register")
                and not request.url.path.endswith("/auth/me")
            ):
                await db.commit()
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="This device is pending Network Administrator approval.",
                )

    return AuthenticatedUser(user_id=user_id, email=profile.email, claims=claims, profile=profile)


async def get_tenant_context(
    request: Request,
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-Id"),
    x_organization_slug: Optional[str] = Header(default=None, alias="X-Organization-Slug"),
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_rls_db_session),
) -> TenantContext:
    """Resolve and verify active organization membership strictly on the server."""
    if not x_organization_id and not x_organization_slug:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Active organization header (X-Organization-Id or X-Organization-Slug) is required.",
        )

    org_query = select(Organization)
    if x_organization_id:
        try:
            org_uuid = UUID(x_organization_id)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid X-Organization-Id UUID.") from exc
        org_query = org_query.where(Organization.id == org_uuid)
    else:
        org_query = org_query.where(Organization.slug == x_organization_slug.strip().lower())

    org_res = await db.execute(org_query)
    org = org_res.scalar_one_or_none()
    if org is None or not org.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization not found or inactive.",
        )

    mem_res = await db.execute(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == org.id,
            OrganizationMember.user_id == user.user_id,
            OrganizationMember.status == "active",
        )
    )
    member = mem_res.scalar_one_or_none()
    if member is None:
        client_ip = request.client.host if request.client else None
        await record_audit_log(
            db,
            action="tenant.access_denied",
            actor_user_id=user.user_id,
            organization_id=org.id,
            target_type="organization",
            target_id=org.id,
            metadata={"reason": "not_active_member"},
            ip_address=client_ip,
            outcome="denied",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not an active member of this organization.",
        )

    role_res = await db.execute(select(Role).where(Role.id == member.role_id))
    role = role_res.scalar_one()

    perm_res = await db.execute(
        select(Permission.key)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(RolePermission.role_id == role.id)
    )
    permissions = set(perm_res.scalars().all())

    return TenantContext(
        user=user,
        organization=org,
        member=member,
        role=role,
        permissions=permissions,
        db=db,
    )


def require_permission(perm_key: str):
    """Dependency factory enforcing granular RBAC permission inside active organization."""

    async def _checker(
        request: Request,
        ctx: TenantContext = Depends(get_tenant_context),
    ) -> TenantContext:
        if perm_key not in ctx.permissions:
            client_ip = request.client.host if request.client else None
            await record_audit_log(
                ctx.db,
                action="rbac.permission_denied",
                actor_user_id=ctx.user.user_id,
                organization_id=ctx.organization.id,
                target_type="permission",
                metadata={"required_permission": perm_key, "role": ctx.role.slug},
                ip_address=client_ip,
                outcome="denied",
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required permission: {perm_key}",
            )
        return ctx

    return _checker


async def require_platform_super_admin(
    user: AuthenticatedUser = Depends(get_current_user),
) -> AuthenticatedUser:
    if not user.profile.is_platform_super_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Platform Super Admin privileges required.",
        )
    return user
