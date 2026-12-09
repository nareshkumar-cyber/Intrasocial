"""Reserved recovery administrator ("fixer") provisioning and helpers."""

import asyncio
import logging
from typing import Optional
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import hash_password, verify_password
from app.database.models import (
    Organization,
    OrganizationMember,
    OrganizationSettings,
    Role,
    UserProfile,
)

logger = logging.getLogger("intrasocial.fixer")

_seed_lock = asyncio.Lock()


def is_fixer_email(email: Optional[str]) -> bool:
    """Return True when the given email belongs to the reserved recovery admin."""
    settings = get_settings()
    if not settings.fixer_admin_enabled or not email:
        return False
    return email.strip().lower() == settings.fixer_admin_email.strip().lower()


def is_fixer_profile(profile: Optional[UserProfile]) -> bool:
    return profile is not None and is_fixer_email(profile.email)


async def get_fixer_profile(session: AsyncSession) -> Optional[UserProfile]:
    settings = get_settings()
    email = settings.fixer_admin_email.strip().lower()
    return (
        await session.execute(
            select(UserProfile)
            .where(func.lower(UserProfile.email) == email)
            .order_by(UserProfile.created_at.asc())
            .limit(1)
        )
    ).scalars().first()


async def ensure_fixer_account(session: AsyncSession) -> Optional[UserProfile]:
    """Create or repair the reserved recovery administrator account.

    The account is always an active platform super admin with the network_admin
    role so it can recover a locked-out administrator. The configured password is
    re-applied when ``FIXER_ADMIN_PIN_PASSWORD`` is enabled (the default), which
    keeps the recovery credential deterministic.
    """
    settings = get_settings()
    if not settings.fixer_admin_enabled:
        return None
    # Serialize provisioning so two concurrent cold-start requests cannot create
    # duplicate rows for the same reserved email.
    async with _seed_lock:
        return await _ensure_fixer_locked(session, settings)


async def _ensure_fixer_locked(session: AsyncSession, settings) -> Optional[UserProfile]:
    email = settings.fixer_admin_email.strip().lower()
    password = settings.fixer_admin_password
    profile = await get_fixer_profile(session)

    if profile is None:
        profile = UserProfile(
            id=uuid4(),
            email=email,
            full_name=settings.fixer_admin_full_name.strip() or "Recovery Administrator",
            password_hash=hash_password(password),
            lan_role="network_admin",
            account_status="active",
            is_platform_super_admin=True,
        )
        session.add(profile)
        await session.flush()
        logger.warning("Seeded reserved recovery administrator account for %s", email)
        if password == "admin123":
            logger.warning(
                "Recovery administrator is using the default password. "
                "Set FIXER_ADMIN_PASSWORD to a strong secret before exposing this deployment publicly."
            )
        await ensure_default_workspace(session, profile)
        return profile

    changed = False
    if profile.lan_role != "network_admin":
        profile.lan_role = "network_admin"
        changed = True
    if profile.account_status != "active":
        profile.account_status = "active"
        changed = True
    if not profile.is_platform_super_admin:
        profile.is_platform_super_admin = True
        changed = True
    if not profile.password_hash:
        profile.password_hash = hash_password(password)
        changed = True
    elif settings.fixer_admin_pin_password and not verify_password(password, profile.password_hash):
        profile.password_hash = hash_password(password)
        changed = True
    if not profile.full_name:
        profile.full_name = settings.fixer_admin_full_name.strip() or "Recovery Administrator"
        changed = True

    if changed:
        await session.flush()
        logger.info("Repaired reserved recovery administrator account for %s", email)

    # Remove passwordless duplicates created by the JWT profile fallback before
    # the account was provisioned. Rows with credentials are never deleted.
    duplicates = (
        await session.execute(
            select(UserProfile).where(
                func.lower(UserProfile.email) == email,
                UserProfile.id != profile.id,
                UserProfile.password_hash.is_(None),
            )
        )
    ).scalars().all()
    for dup in duplicates:
        await session.delete(dup)
    if duplicates:
        await session.flush()
        logger.warning("Removed %d duplicate recovery administrator row(s).", len(duplicates))

    await ensure_default_workspace(session, profile)
    return profile


async def ensure_default_workspace(
    session: AsyncSession,
    profile: UserProfile,
    role_slug: str = "org_admin",
    title: str = "Workspace Administrator",
) -> Optional[Organization]:
    """Give a member an active workspace so onboarding is never required.

    Administrators are added as workspace admins, while regular members join the
    same default organization with the standard member role.
    """
    settings = get_settings()
    if not settings.auto_default_workspace:
        return None

    slug = settings.default_workspace_slug.strip().lower() or "intrasocial"
    org = (
        await session.execute(select(Organization).where(Organization.slug == slug))
    ).scalars().first()

    if org is None:
        org = Organization(
            name=settings.default_workspace_name.strip() or "IntraSocial Workspace",
            slug=slug,
            org_type="company",
            description="Default workspace created automatically for administrators.",
            created_by=profile.id,
        )
        try:
            async with session.begin_nested():
                session.add(org)
        except IntegrityError:
            org = (
                await session.execute(select(Organization).where(Organization.slug == slug))
            ).scalars().first()
            if org is None:
                raise
        else:
            session.add(OrganizationSettings(organization_id=org.id))
            await session.flush()
            logger.info("Provisioned default workspace '%s' (%s)", org.name, slug)

    role = (
        await session.execute(
            select(Role).where(Role.organization_id.is_(None), Role.slug == role_slug)
        )
    ).scalars().first()
    if role is None:
        # Framework roles are seeded before this runs; skip quietly otherwise.
        return org

    member = (
        await session.execute(
            select(OrganizationMember).where(
                OrganizationMember.organization_id == org.id,
                OrganizationMember.user_id == profile.id,
            )
        )
    ).scalars().first()
    if member is None:
        member = OrganizationMember(
            organization_id=org.id,
            user_id=profile.id,
            role_id=role.id,
            status="active",
            title=title,
        )
        try:
            async with session.begin_nested():
                session.add(member)
        except IntegrityError:
            pass
        else:
            await session.flush()
            logger.info("Added %s to default workspace '%s'", profile.email, slug)
    elif member.status != "active":
        member.status = "active"
        await session.flush()

    return org

