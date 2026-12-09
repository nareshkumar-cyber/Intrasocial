"""Network access policy: pin the platform to the host's current public IP.

On a cloud host (Vercel) the server cannot see a laptop's private LAN address.
Devices connected to the same hotspot normally share one public IP, so the
administrator can pin access to that observed IP. Everything else is blocked.
"""

import ipaddress
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import NetworkAccessPolicy
from app.database.session import get_session_factory

_CACHE_TTL_SECONDS = 5.0
_cache: Dict[str, Any] = {"value": None, "expires": 0.0}


def normalize_network(ip_str: str) -> Optional[str]:
    """Turn an observed client IP into the network we allow.

    IPv4 is pinned exactly (/32). IPv6 uses the subscriber /64 because mobile
    networks commonly assign a different address to each device in the same
    hotspot.
    """
    try:
        addr = ipaddress.ip_address((ip_str or "").strip())
    except ValueError:
        return None
    prefix = 32 if addr.version == 4 else 64
    return str(ipaddress.ip_network(f"{addr}/{prefix}", strict=False))


def policy_allows(policy: Optional[Dict[str, Any]], ip_str: str) -> bool:
    if not policy or not policy.get("enabled"):
        return True
    networks = policy.get("allowed_networks") or []
    try:
        addr = ipaddress.ip_address((ip_str or "").strip())
    except ValueError:
        return False
    for cidr in networks:
        try:
            if addr in ipaddress.ip_network(cidr, strict=False):
                return True
        except ValueError:
            continue
    return False


def invalidate_policy_cache() -> None:
    _cache["expires"] = 0.0


async def get_cached_policy(force: bool = False) -> Optional[Dict[str, Any]]:
    """Return the active lock policy, cached briefly to avoid a query per request."""
    now = time.monotonic()
    if not force and now < _cache["expires"]:
        return _cache["value"]

    value = _cache["value"]
    try:
        factory = get_session_factory()
        async with factory() as session:
            row = await session.get(NetworkAccessPolicy, 1)
            value = (
                None
                if row is None
                else {
                    "enabled": bool(row.enabled),
                    "allowed_networks": list(row.allowed_networks or []),
                    "locked_at": row.locked_at.isoformat() if row.locked_at else None,
                }
            )
    except Exception:
        # Keep the last known value so a transient database error cannot
        # silently open a locked network.
        pass

    _cache["value"] = value
    _cache["expires"] = now + _CACHE_TTL_SECONDS
    return value


async def set_policy(
    session: AsyncSession,
    *,
    enabled: bool,
    networks: List[str],
    user_id: Optional[UUID],
) -> NetworkAccessPolicy:
    row = await session.get(NetworkAccessPolicy, 1)
    if row is None:
        row = NetworkAccessPolicy(id=1, enabled=enabled, allowed_networks=networks)
        session.add(row)
    else:
        row.enabled = enabled
        row.allowed_networks = networks
        row.locked_by = user_id
    row.locked_at = datetime.now(timezone.utc) if enabled else None
    await session.flush()

    # Update the in-process cache immediately so the next request sees the change.
    _cache["value"] = {
        "enabled": enabled,
        "allowed_networks": list(networks),
        "locked_at": row.locked_at.isoformat() if row.locked_at else None,
    }
    _cache["expires"] = time.monotonic() + _CACHE_TTL_SECONDS
    return row
