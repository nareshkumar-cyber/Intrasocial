import ipaddress
import socket
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set
from urllib.parse import quote, urlsplit

from app.core.config import get_settings


def _is_usable_lan_ipv4(ip_str: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    if addr.version != 4 or addr.is_loopback or addr.is_link_local or addr.is_unspecified:
        return False
    return addr.is_private


def _score_lan_ip(ip_str: str) -> int:
    """Rank private IPv4 addresses so hotspot / Wi-Fi interfaces win over virtual adapters."""
    if ip_str.startswith("192.168.43."):  # Android hotspot
        return 100
    if ip_str.startswith("192.168.137."):  # Windows mobile hotspot
        return 98
    if ip_str.startswith("172.20.10."):  # iOS personal hotspot
        return 96
    if ip_str.startswith("192.168."):
        return 85
    if ip_str.startswith("10."):
        return 75
    if ip_str.startswith("172.17."):  # Docker default bridge
        return 15
    if ip_str.startswith("172."):
        return 35
    return 10


def discover_ipv4_candidates() -> List[str]:
    """Discover local private IPv4 addresses using hostname resolution and UDP route probing."""
    candidates: Set[str] = set()

    # 1. Hostname address resolution
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip_str = info[4][0]
            if _is_usable_lan_ipv4(ip_str):
                candidates.add(ip_str)
    except OSError:
        pass

    # 2. UDP route probe (no packets are transmitted; OS picks outbound interface)
    for target in ("192.168.43.1", "192.168.137.1", "172.20.10.1", "192.168.1.1", "10.0.0.1"):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.settimeout(0.2)
                sock.connect((target, 80))
                ip_str = sock.getsockname()[0]
                if _is_usable_lan_ipv4(ip_str):
                    candidates.add(ip_str)
        except OSError:
            continue

    return sorted(candidates, key=_score_lan_ip, reverse=True)


def check_tcp_port(host: str, port: int, timeout: float = 0.4) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def resolve_public_origin(request: Any) -> Optional[str]:
    """Resolve the public frontend origin for the QR / join link.

    Priority: configured PUBLIC_APP_URL, then the browser Origin header, then
    forwarded host headers. Loopback origins are ignored so a local admin still
    gets the real hotspot IP instead of localhost.
    """
    settings = get_settings()
    configured = settings.public_app_url.strip()
    if configured:
        return configured.rstrip("/")

    def _clean(value: Optional[str]) -> Optional[str]:
        if not value:
            return None
        value = value.split(",")[0].strip()
        try:
            host = urlsplit(value).hostname
        except ValueError:
            return None
        if not host or host in ("localhost", "127.0.0.1", "::1", "0.0.0.0"):
            return None
        return value.rstrip("/")

    origin = _clean(request.headers.get("origin"))
    if origin:
        return origin

    host = request.headers.get("x-forwarded-host") or request.headers.get("host")
    if host:
        proto = request.headers.get("x-forwarded-proto") or request.url.scheme
        return _clean(f"{proto.split(',')[0].strip()}://{host.split(',')[0].strip()}")
    return None


class NetworkDetector:
    """Tracks the host's active LAN/hotspot IPv4 address, reachability, and IP change events."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last_ip: Optional[str] = None
        self._last_checked_at: Optional[datetime] = None
        self._remote_clients: Set[str] = set()

    def record_remote_client(self, ip_str: str) -> None:
        if _is_usable_lan_ipv4(ip_str):
            with self._lock:
                self._remote_clients.add(ip_str)

    def get_status(
        self,
        force_refresh: bool = False,
        public_origin: Optional[str] = None,
        client_ip: Optional[str] = None,
    ) -> Dict[str, Any]:
        settings = get_settings()
        candidates = discover_ipv4_candidates()

        env_ip = settings.host_lan_ip.strip()
        if env_ip and _is_usable_lan_ipv4(env_ip):
            host_ip: Optional[str] = env_ip
            if env_ip not in candidates:
                candidates.insert(0, env_ip)
        else:
            # Exclude Docker-only bridge 172.17.x.x if it is the only candidate
            non_container = [c for c in candidates if not c.startswith("172.17.")]
            host_ip = non_container[0] if non_container else None

        now = datetime.now(timezone.utc)
        ip_changed = False
        with self._lock:
            if force_refresh or self._last_ip != host_ip:
                ip_changed = self._last_ip is not None and self._last_ip != host_ip
                self._last_ip = host_ip
            self._last_checked_at = now
            remote_count = len(self._remote_clients)

        backend_port = settings.backend_port
        frontend_port = settings.frontend_port
        public_base = (public_origin or "").strip().rstrip("/") or None

        if public_base:
            # Cloud deployment (for example Vercel/Neon). The backend cannot see
            # the visitor's LAN, so the QR must point at the public join page.
            frontend_url = public_base
            backend_url = f"{public_base}{settings.api_v1_prefix}"
            ws_scheme = "wss" if public_base.startswith("https://") else "ws"
            ws_url = f"{ws_scheme}://{public_base.split('://', 1)[-1]}{settings.api_v1_prefix}"
            approved_subnet = None
            backend_reachable = True
            frontend_reachable = True
            network_status = "connected"
            qr_ready = True
            mode = "public"
        elif host_ip:
            backend_reachable = check_tcp_port(host_ip, backend_port)
            frontend_reachable = check_tcp_port(host_ip, frontend_port)
            frontend_url = f"http://{host_ip}:{frontend_port}"
            backend_url = f"http://{host_ip}:{backend_port}"
            ws_url = f"ws://{host_ip}:{backend_port}/api/v1"
            approved_subnet = str(ipaddress.ip_network(f"{host_ip}/24", strict=False))
            network_status = "connected" if backend_reachable else "limited"
            qr_ready = True
            mode = "lan"
        else:
            backend_reachable = False
            frontend_reachable = False
            frontend_url = None
            backend_url = None
            ws_url = None
            approved_subnet = None
            network_status = "disconnected"
            qr_ready = False
            mode = "offline"

        join_url: Optional[str] = None
        if frontend_url and settings.quick_join_enabled:
            join_url = f"{frontend_url.rstrip('/')}/join"
            token = settings.quick_join_token.strip()
            if token:
                join_url += f"?invite={quote(token)}"

        isolation_warning: Optional[str] = None
        if mode == "offline":
            isolation_warning = (
                "No active Wi-Fi or mobile hotspot IPv4 interface detected. "
                "Connect this host laptop to your mobile hotspot or private LAN and click Refresh Network."
            )
        elif mode == "lan" and not backend_reachable:
            isolation_warning = (
                f"Backend port {backend_port} is not reachable on {host_ip}. "
                "Ensure the server is bound to 0.0.0.0 and Windows Firewall allows inbound TCP traffic on private networks."
            )
        elif mode == "lan" and not frontend_reachable:
            isolation_warning = (
                f"Frontend port {frontend_port} did not respond on {host_ip}. "
                "Start the frontend dev server (--host 0.0.0.0) or Docker frontend container."
            )
        elif mode == "lan" and remote_count == 0:
            isolation_warning = (
                "No remote LAN devices have connected yet. If phones on the same hotspot cannot load the QR URL, "
                "check that AP/Client Isolation is disabled on the hotspot and Windows Firewall allows Private network ports "
                f"{frontend_port} and {backend_port}."
            )

        return {
            "host_ip": host_ip,
            "mode": mode,
            "public_url": public_base,
            "join_url": join_url,
            "join_token_required": bool(settings.quick_join_token.strip()),
            "client_ip": client_ip,
            "interfaces": candidates,
            "frontend_port": frontend_port,
            "backend_port": backend_port,
            "frontend_url": frontend_url,
            "backend_url": backend_url,
            "ws_url": ws_url,
            "network_status": network_status,
            "server_status": "running",
            "qr_ready": qr_ready,
            "ip_changed": ip_changed,
            "lan_only_access": settings.lan_only_access,
            "approved_subnet": approved_subnet,
            "allowed_subnets": settings.allowed_subnets_list,
            "reachability": {
                "backend_reachable": backend_reachable,
                "frontend_reachable": frontend_reachable,
                "remote_clients_seen": remote_count,
            },
            "client_isolation_warning": isolation_warning,
            "last_checked_at": now.isoformat(),
        }


network_detector = NetworkDetector()
