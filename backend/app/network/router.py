import ipaddress
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import AuthenticatedUser, get_current_user, get_rls_db_session
from app.auth.fixer import is_fixer_email
from app.core.config import get_settings
from app.database.models import (
    AuthorizedDevice,
    NetworkAccessPolicy,
    OrganizationMember,
    Role,
    UserProfile,
    UserSession,
)
from app.messaging.hub import realtime_hub
from app.network.access import (
    get_cached_policy,
    normalize_network,
    policy_allows,
    set_policy,
)
from app.network.detector import network_detector, resolve_public_origin
from app.security.audit import record_audit_log

router = APIRouter(prefix="/network", tags=["network"])

ONLINE_HEARTBEAT_WINDOW_SECONDS = 90


async def require_network_admin(
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_rls_db_session),
) -> AuthenticatedUser:
    if user.profile.is_platform_super_admin or user.profile.lan_role == "network_admin":
        return user

    # Also allow Organization Admins to manage LAN membership
    admin_role = (
        await db.execute(
            select(OrganizationMember)
            .join(Role, Role.id == OrganizationMember.role_id)
            .where(
                OrganizationMember.user_id == user.user_id,
                OrganizationMember.status == "active",
                Role.slug.in_(["org_admin", "super_admin"]),
            )
        )
    ).scalar_one_or_none()
    if admin_role is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Network Administrator privileges required.",
        )
    return user


async def _with_access_lock(info: Dict[str, Any], client_ip: Optional[str]) -> Dict[str, Any]:
    policy = await get_cached_policy()
    enabled = bool(policy and policy.get("enabled"))
    allowed = policy_allows(policy, client_ip or "")
    info["client_ip"] = client_ip
    info["access_allowed"] = allowed
    info["network_lock"] = {
        "enabled": enabled,
        # Do not reveal the host's public IP to devices that are blocked.
        "allowed_networks": list(policy.get("allowed_networks") or []) if (enabled and allowed and policy) else [],
    }
    if enabled and not allowed:
        info["access_message"] = "This device is not on the host network."
    return info


@router.get("/status")
async def get_network_status(request: Request) -> Dict[str, Any]:
    """Return current LAN/hotspot IPv4 address, platform URLs, and reachability status."""
    client_ip = getattr(request.state, "resolved_client_ip", None) or (
        request.client.host if request.client else None
    )
    info = network_detector.get_status(
        force_refresh=False,
        public_origin=resolve_public_origin(request),
        client_ip=client_ip,
    )
    return await _with_access_lock(info, client_ip)


@router.post("/refresh")
async def refresh_network_status(request: Request) -> Dict[str, Any]:
    """Force re-detection of LAN/hotspot IPv4 interfaces and notify connected clients if IP changed."""
    client_ip = getattr(request.state, "resolved_client_ip", None) or (
        request.client.host if request.client else None
    )
    info = network_detector.get_status(
        force_refresh=True,
        public_origin=resolve_public_origin(request),
        client_ip=client_ip,
    )
    info = await _with_access_lock(info, client_ip)
    if info.get("ip_changed"):
        await realtime_hub.broadcast_to_all({"type": "network.ip_changed", "network": info})
    return info


class NetworkLockAllowIn(BaseModel):
    network: str = Field(min_length=3, max_length=80)


@router.get("/lock")
async def get_network_lock(
    request: Request,
    admin: AuthenticatedUser = Depends(require_network_admin),
    db: AsyncSession = Depends(get_rls_db_session),
) -> Dict[str, Any]:
    """Show the current IP lock state and the caller's observed public IP."""
    client_ip = getattr(request.state, "resolved_client_ip", None) or (
        request.client.host if request.client else None
    )
    row = await db.get(NetworkAccessPolicy, 1)
    return {
        "enabled": bool(row.enabled) if row else False,
        "allowed_networks": list(row.allowed_networks or []) if row else [],
        "locked_at": row.locked_at.isoformat() if row and row.locked_at else None,
        "client_ip": client_ip,
        "suggested_network": normalize_network(client_ip or ""),
    }


@router.post("/lock/enable")
async def enable_network_lock(
    request: Request,
    admin: AuthenticatedUser = Depends(require_network_admin),
    db: AsyncSession = Depends(get_rls_db_session),
) -> Dict[str, Any]:
    """Pin access to the caller's current public IP (the hotspot's shared IP)."""
    client_ip = getattr(request.state, "resolved_client_ip", None) or (
        request.client.host if request.client else None
    )
    network = normalize_network(client_ip or "")
    if not network:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Could not determine the current public IP. Refresh the network and try again.",
        )
    await set_policy(db, enabled=True, networks=[network], user_id=admin.user_id)
    await db.commit()
    await record_audit_log(
        db,
        action="network.lock_enabled",
        actor_user_id=admin.user_id,
        target_type="network_access_policy",
        metadata={"network": network, "client_ip": client_ip},
        ip_address=client_ip,
    )
    await db.commit()
    return {
        "enabled": True,
        "allowed_networks": [network],
        "client_ip": client_ip,
        "message": f"Locked to {network}. Only devices on this network can use the platform.",
    }


@router.post("/lock/disable")
async def disable_network_lock(
    request: Request,
    admin: AuthenticatedUser = Depends(require_network_admin),
    db: AsyncSession = Depends(get_rls_db_session),
) -> Dict[str, Any]:
    """Remove the IP lock so any network can access the platform again."""
    client_ip = getattr(request.state, "resolved_client_ip", None) or (
        request.client.host if request.client else None
    )
    row = await db.get(NetworkAccessPolicy, 1)
    networks = list(row.allowed_networks or []) if row else []
    await set_policy(db, enabled=False, networks=networks, user_id=admin.user_id)
    await db.commit()
    await record_audit_log(
        db,
        action="network.lock_disabled",
        actor_user_id=admin.user_id,
        target_type="network_access_policy",
        metadata={"previous_networks": networks},
        ip_address=client_ip,
    )
    await db.commit()
    return {"enabled": False, "allowed_networks": networks, "client_ip": client_ip, "message": "Network lock removed."}


@router.post("/lock/allow")
async def allow_network_lock(
    payload: NetworkLockAllowIn,
    request: Request,
    admin: AuthenticatedUser = Depends(require_network_admin),
    db: AsyncSession = Depends(get_rls_db_session),
) -> Dict[str, Any]:
    """Add an extra allowed IP/CIDR (for example a second phone on the hotspot)."""
    try:
        network = str(ipaddress.ip_network(payload.network.strip(), strict=False))
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Enter a valid IP address or CIDR block.",
        )
    client_ip = getattr(request.state, "resolved_client_ip", None) or (
        request.client.host if request.client else None
    )
    row = await db.get(NetworkAccessPolicy, 1)
    networks = list(row.allowed_networks or []) if row else []
    if network not in networks:
        networks.append(network)
    await set_policy(db, enabled=True, networks=networks, user_id=admin.user_id)
    await db.commit()
    return {"enabled": True, "allowed_networks": networks, "client_ip": client_ip, "message": f"Added {network}."}


@router.get("/presence")
async def get_member_presence(
    _user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_rls_db_session),
) -> Dict[str, Any]:
    """Member-safe live presence feed showing who is online and how many members are connected."""
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(seconds=ONLINE_HEARTBEAT_WINDOW_SECONDS)

    sessions = (
        await db.execute(
            select(UserSession).where(
                UserSession.is_active == True,  # noqa: E712
                UserSession.revoked_at.is_(None),
            )
        )
    ).scalars().all()

    latest_by_user: Dict[str, datetime] = {}
    online_ids = set()
    for sess in sessions:
        last_seen = sess.last_active_at
        if last_seen.tzinfo is None:
            last_seen = last_seen.replace(tzinfo=timezone.utc)
        uid = str(sess.user_id)
        if uid not in latest_by_user or last_seen > latest_by_user[uid]:
            latest_by_user[uid] = last_seen
        if last_seen >= cutoff:
            online_ids.add(uid)

    profiles = (
        await db.execute(
            select(UserProfile)
            .where(UserProfile.account_status == "active")
            .order_by(UserProfile.full_name.asc())
        )
    ).scalars().all()

    members = []
    for p in profiles:
        uid = str(p.id)
        is_online = uid in online_ids
        last_act = latest_by_user.get(uid) or p.last_login_at
        members.append(
            {
                "user_id": uid,
                "full_name": p.full_name,
                "username": p.username or p.email.split("@")[0],
                "avatar_url": p.avatar_url,
                "designation": p.designation,
                "lan_role": p.lan_role,
                "online": is_online,
                "last_activity": last_act.isoformat() if last_act else None,
            }
        )

    members.sort(key=lambda m: (not m["online"], m["full_name"].lower()))
    return {
        "connected_users_count": len(online_ids),
        "total_members_count": len(members),
        "members": members,
    }


@router.get("/admin/dashboard")
async def get_network_admin_dashboard(
    request: Request,
    admin: AuthenticatedUser = Depends(require_network_admin),
    db: AsyncSession = Depends(get_rls_db_session),
) -> Dict[str, Any]:
    """Network Administrator dashboard: network status, active heartbeat sessions, pending & existing members."""
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(seconds=ONLINE_HEARTBEAT_WINDOW_SECONDS)

    sessions = (
        await db.execute(
            select(UserSession, UserProfile)
            .join(UserProfile, UserProfile.id == UserSession.user_id)
            .where(UserSession.is_active == True, UserSession.revoked_at.is_(None))  # noqa: E712
            .order_by(UserSession.last_active_at.desc())
        )
    ).all()

    active_sessions: List[Dict[str, Any]] = []
    online_user_ids = set()
    for sess, prof in sessions:
        last_seen = sess.last_active_at
        if last_seen.tzinfo is None:
            last_seen = last_seen.replace(tzinfo=timezone.utc)

        is_online = last_seen >= cutoff
        if is_online:
            online_user_ids.add(str(prof.id))
        active_sessions.append(
            {
                "session_id": str(sess.id),
                "user_id": str(prof.id),
                "full_name": prof.full_name,
                "username": prof.username or prof.email.split("@")[0],
                "email": prof.email,
                "lan_role": prof.lan_role,
                "ip_address": sess.ip_address,
                "user_agent": sess.user_agent,
                "device_label": sess.device_label,
                "status": "online" if is_online else "idle",
                "last_activity": last_seen.isoformat(),
            }
        )

    profiles = (
        await db.execute(select(UserProfile).order_by(UserProfile.created_at.desc()))
    ).scalars().all()

    pending_members = []
    members = []
    for p in profiles:
        item = {
            "user_id": str(p.id),
            "full_name": p.full_name,
            "username": p.username or p.email.split("@")[0],
            "email": p.email,
            "lan_role": p.lan_role,
            "account_status": p.account_status,
            "online": str(p.id) in online_user_ids,
            "last_login_at": p.last_login_at.isoformat() if p.last_login_at else None,
            "created_at": p.created_at.isoformat() if p.created_at else None,
        }
        if p.lan_role == "pending_member" or p.account_status == "pending":
            pending_members.append(item)
        else:
            members.append(item)

    device_rows = (
        await db.execute(
            select(AuthorizedDevice, UserProfile)
            .join(UserProfile, UserProfile.id == AuthorizedDevice.user_id)
            .order_by(AuthorizedDevice.last_seen_at.desc())
        )
    ).all()

    devices_list: List[Dict[str, Any]] = []
    active_auth_devices = 0
    pending_devices = 0
    blocked_devices = 0
    for dev, prof in device_rows:
        dev_seen = dev.last_seen_at
        if dev_seen.tzinfo is None:
            dev_seen = dev_seen.replace(tzinfo=timezone.utc)
        is_dev_active = dev.status == "approved" and dev_seen >= cutoff
        if is_dev_active:
            active_auth_devices += 1
        if dev.status == "pending":
            pending_devices += 1
        if dev.status in ("blocked", "revoked"):
            blocked_devices += 1
        devices_list.append(
            {
                "device_id": str(dev.id),
                "device_identifier": dev.device_identifier,
                "device_name": dev.device_name,
                "device_type": dev.device_type,
                "status": dev.status,
                "last_ip_address": dev.last_ip_address,
                "last_seen_at": dev_seen.isoformat(),
                "created_at": dev.created_at.isoformat() if dev.created_at else None,
                "user_id": str(prof.id),
                "full_name": prof.full_name,
                "username": prof.username or prof.email.split("@")[0],
                "online": is_dev_active,
            }
        )

    client_ip = getattr(request.state, "resolved_client_ip", None) or (
        request.client.host if request.client else None
    )
    network_info = network_detector.get_status(
        force_refresh=False,
        public_origin=resolve_public_origin(request),
        client_ip=client_ip,
    )

    return {
        "network": await _with_access_lock(network_info, client_ip),
        "connected_users_count": len(online_user_ids),
        "total_registered_members": len(profiles),
        "total_registered_devices": len(devices_list),
        "active_authorized_devices_count": active_auth_devices,
        "pending_devices_count": pending_devices,
        "blocked_devices_count": blocked_devices,
        "devices": devices_list,
        "active_sessions": active_sessions,
        "pending_requests": pending_members,
        "members": members,
    }


class DeviceRegisterIn(BaseModel):
    device_identifier: str = Field(min_length=4, max_length=128)
    device_name: str = Field(default="LAN Browser", max_length=200)
    device_type: str = Field(default="browser", max_length=40)


@router.post("/devices/register")
async def register_device(
    payload: DeviceRegisterIn,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_rls_db_session),
) -> Dict[str, Any]:
    """Register or revalidate the caller's device against the device authorization database."""
    settings = get_settings()
    resolved_ip = getattr(request.state, "resolved_client_ip", None) or (request.client.host if request.client else "unknown")
    ua = request.headers.get("user-agent", "")[:500]
    dev = (
        await db.execute(
            select(AuthorizedDevice).where(
                AuthorizedDevice.user_id == user.user_id,
                AuthorizedDevice.device_identifier == payload.device_identifier.strip(),
            )
        )
    ).scalar_one_or_none()
    if dev is None:
        initial_status = (
            "approved"
            if (user.profile.lan_role == "network_admin" or user.profile.is_platform_super_admin or settings.auto_approve_devices)
            else "pending"
        )
        dev = AuthorizedDevice(
            user_id=user.user_id,
            device_identifier=payload.device_identifier.strip(),
            device_name=payload.device_name,
            device_type=payload.device_type,
            user_agent=ua,
            last_ip_address=resolved_ip,
            status=initial_status,
            approved_at=datetime.now(timezone.utc) if initial_status == "approved" else None,
        )
        db.add(dev)
        await db.flush()
    else:
        dev.device_name = payload.device_name or dev.device_name
        dev.last_ip_address = resolved_ip
        dev.last_seen_at = datetime.now(timezone.utc)
        await db.flush()

    return {
        "device_id": str(dev.id),
        "device_identifier": dev.device_identifier,
        "status": dev.status,
        "last_ip_address": dev.last_ip_address,
    }


@router.post("/admin/devices/{device_id}/{action}")
async def manage_device_status(
    device_id: UUID,
    action: str,
    admin: AuthenticatedUser = Depends(require_network_admin),
    db: AsyncSession = Depends(get_rls_db_session),
) -> Dict[str, Any]:
    action_map = {
        "approve": "approved",
        "reject": "revoked",
        "block": "blocked",
        "revoke": "revoked",
    }
    if action not in action_map:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported device action.")
    dev = (await db.execute(select(AuthorizedDevice).where(AuthorizedDevice.id == device_id))).scalar_one_or_none()
    if dev is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found.")

    dev.status = action_map[action]
    if dev.status == "approved":
        dev.approved_by = admin.user_id
        dev.approved_at = datetime.now(timezone.utc)

    await record_audit_log(
        db,
        action=f"network.device_{dev.status}",
        actor_user_id=admin.user_id,
        target_type="authorized_device",
        target_id=dev.id,
        metadata={"device_identifier": dev.device_identifier, "owner_user_id": str(dev.user_id)},
    )
    await db.flush()
    return {"device_id": str(dev.id), "status": dev.status}


@router.post("/admin/members/{user_id}/approve")
async def approve_member(
    user_id: UUID,
    admin: AuthenticatedUser = Depends(require_network_admin),
    db: AsyncSession = Depends(get_rls_db_session),
) -> Dict[str, Any]:
    target = (await db.execute(select(UserProfile).where(UserProfile.id == user_id))).scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    target.lan_role = "approved_member"
    target.account_status = "active"

    # Also activate any pending organization memberships for this user
    org_mems = (
        await db.execute(select(OrganizationMember).where(OrganizationMember.user_id == user_id))
    ).scalars().all()
    for mem in org_mems:
        if mem.status == "pending":
            mem.status = "active"

    await record_audit_log(
        db,
        action="network.member_approved",
        actor_user_id=admin.user_id,
        target_type="user_profile",
        target_id=user_id,
    )
    await db.flush()
    return {"status": "approved", "user_id": str(user_id), "lan_role": target.lan_role}


@router.post("/admin/members/{user_id}/reject")
async def reject_member(
    user_id: UUID,
    admin: AuthenticatedUser = Depends(require_network_admin),
    db: AsyncSession = Depends(get_rls_db_session),
) -> Dict[str, Any]:
    if user_id == admin.user_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot reject your own admin account.")
    target = (await db.execute(select(UserProfile).where(UserProfile.id == user_id))).scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if is_fixer_email(target.email):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The reserved recovery administrator cannot be rejected.",
        )

    target.lan_role = "blocked_member"
    target.account_status = "rejected"
    await db.execute(delete(UserSession).where(UserSession.user_id == user_id))

    await record_audit_log(
        db,
        action="network.member_rejected",
        actor_user_id=admin.user_id,
        target_type="user_profile",
        target_id=user_id,
    )
    await db.flush()
    return {"status": "rejected", "user_id": str(user_id)}


@router.post("/admin/members/{user_id}/block")
async def block_member(
    user_id: UUID,
    admin: AuthenticatedUser = Depends(require_network_admin),
    db: AsyncSession = Depends(get_rls_db_session),
) -> Dict[str, Any]:
    if user_id == admin.user_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot block your own admin account.")
    target = (await db.execute(select(UserProfile).where(UserProfile.id == user_id))).scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if is_fixer_email(target.email):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The reserved recovery administrator cannot be blocked.",
        )

    target.lan_role = "blocked_member"
    target.account_status = "blocked"
    await db.execute(delete(UserSession).where(UserSession.user_id == user_id))

    org_mems = (
        await db.execute(select(OrganizationMember).where(OrganizationMember.user_id == user_id))
    ).scalars().all()
    for mem in org_mems:
        mem.status = "blocked"

    await record_audit_log(
        db,
        action="network.member_blocked",
        actor_user_id=admin.user_id,
        target_type="user_profile",
        target_id=user_id,
    )
    await db.flush()
    return {"status": "blocked", "user_id": str(user_id)}


@router.delete("/admin/members/{user_id}")
async def remove_member(
    user_id: UUID,
    admin: AuthenticatedUser = Depends(require_network_admin),
    db: AsyncSession = Depends(get_rls_db_session),
) -> Dict[str, Any]:
    if user_id == admin.user_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot remove your own admin account.")
    target = (await db.execute(select(UserProfile).where(UserProfile.id == user_id))).scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if is_fixer_email(target.email):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The reserved recovery administrator cannot be removed.",
        )

    await db.execute(delete(UserSession).where(UserSession.user_id == user_id))
    await db.execute(delete(OrganizationMember).where(OrganizationMember.user_id == user_id))
    target.lan_role = "blocked_member"
    target.account_status = "removed"

    await record_audit_log(
        db,
        action="network.member_removed",
        actor_user_id=admin.user_id,
        target_type="user_profile",
        target_id=user_id,
    )
    await db.flush()
    return {"status": "removed", "user_id": str(user_id)}
