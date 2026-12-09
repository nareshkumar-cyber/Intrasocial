import ipaddress
import os
from typing import Callable, List

from fastapi import Request, Response, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import get_settings
from app.network.access import get_cached_policy, policy_allows
from app.network.detector import network_detector


def _parse_networks(cidrs: List[str]):
    nets = []
    for cidr in cidrs:
        try:
            nets.append(ipaddress.ip_network(cidr, strict=False))
        except ValueError:
            continue
    return nets


def _ip_in_networks(ip_str: str, networks) -> bool:
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return any(addr in net for net in networks)


def resolve_client_ip(request: Request) -> str:
    """Resolve real client IP, trusting proxy headers only from configured trusted proxies."""
    settings = get_settings()
    peer_ip = request.client.host if request.client else "127.0.0.1"
    if peer_ip == "testclient":
        return "127.0.0.1"

    if settings.trust_proxy_headers:
        trusted_nets = _parse_networks(settings.trusted_proxies_list)
        if _ip_in_networks(peer_ip, trusted_nets):
            xff = request.headers.get("x-forwarded-for")
            if xff:
                # Take the right-most hop not in trusted proxies
                hops = [h.strip() for h in xff.split(",") if h.strip()]
                for hop in reversed(hops):
                    if not _ip_in_networks(hop, trusted_nets):
                        return hop
                if hops:
                    return hops[0]
            x_real = request.headers.get("x-real-ip")
            if x_real:
                return x_real.strip()

    return peer_ip


def _is_lock_exempt(path: str) -> bool:
    """Paths that must stay reachable so an administrator can recover the lock."""
    clean = path.rstrip("/")
    return (
        clean.endswith("/health")
        or clean.endswith("/network/status")
        or "/network/lock" in clean
        or clean.endswith("/auth/local/login")
        or "/auth/fixer" in clean
    )


class PrivateNetworkAccessMiddleware(BaseHTTPMiddleware):
    """Restricts API access to approved private LAN / hotspot subnets when LAN_ONLY_ACCESS is enabled."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        settings = get_settings()
        client_ip = resolve_client_ip(request)
        request.state.resolved_client_ip = client_ip

        # Admin-pinned public IP lock (works on cloud hosts such as Vercel).
        lock_policy = await get_cached_policy()
        lock_enabled = bool(lock_policy and lock_policy.get("enabled"))
        lock_allows = policy_allows(lock_policy, client_ip)
        request.state.network_lock_enabled = lock_enabled
        request.state.network_access_allowed = lock_allows
        if (
            lock_enabled
            and not lock_allows
            and request.method != "OPTIONS"
            and not _is_lock_exempt(request.url.path)
        ):
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={
                    "detail": (
                        f"Access denied for IP '{client_ip}'. This device is not on the "
                        "host network. Connect to the host hotspot or ask the administrator to unlock."
                    ),
                    "code": "network_locked",
                    "client_ip": client_ip,
                    "allowed_networks": lock_policy.get("allowed_networks", []),
                },
            )

        lan_only = settings.lan_only_access
        if os.getenv("VERCEL") and os.getenv("LAN_ONLY_ACCESS") is None:
            lan_only = False

        if lan_only:
            allowed_nets = _parse_networks(settings.allowed_subnets_list)
            if not _ip_in_networks(client_ip, allowed_nets):
                return JSONResponse(
                    status_code=status.HTTP_403_FORBIDDEN,
                    content={
                        "detail": (
                            f"Access denied for IP '{client_ip}'. "
                            "IntraSocial is restricted to the approved private LAN / hotspot network."
                        )
                    },
                )
            if settings.strict_hotspot_subnet:
                net_info = network_detector.get_status(force_refresh=False)
                active_subnet = net_info.get("approved_subnet")
                if active_subnet:
                    strict_nets = _parse_networks([active_subnet, "127.0.0.0/8", "::1/128"] + settings.trusted_proxies_list)
                    if not _ip_in_networks(client_ip, strict_nets):
                        return JSONResponse(
                            status_code=status.HTTP_403_FORBIDDEN,
                            content={
                                "detail": (
                                    f"Access denied for IP '{client_ip}'. "
                                    f"Device must be on the active hotspot subnet ({active_subnet})."
                                )
                            },
                        )

        network_detector.record_remote_client(client_ip)
        return await call_next(request)
