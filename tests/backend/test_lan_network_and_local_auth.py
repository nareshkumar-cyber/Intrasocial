from pathlib import Path
from unittest.mock import patch
from fastapi import Request
import pytest

from app.core.config import get_settings
from app.network.middleware import resolve_client_ip


@pytest.mark.asyncio
async def test_network_status_and_qr_url_never_use_localhost(client):
    resp = await client.get("/api/v1/network/status")
    assert resp.status_code == 200
    data = resp.json()
    assert data["server_status"] == "running"
    if data["frontend_url"]:
        assert "localhost" not in data["frontend_url"]
        assert "127.0.0.1" not in data["frontend_url"]

    refreshed = await client.post("/api/v1/network/refresh")
    assert refreshed.status_code == 200


@pytest.mark.asyncio
async def test_private_network_middleware_blocks_public_ip(client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "lan_only_access", True)
    monkeypatch.setattr(settings, "trust_proxy_headers", True)
    monkeypatch.setattr(settings, "trusted_proxies", "127.0.0.1")

    # Request via trusted local proxy with public X-Forwarded-For -> must be rejected (403)
    blocked = await client.get(
        "/api/v1/network/status",
        headers={"X-Forwarded-For": "203.0.113.10"},
    )
    assert blocked.status_code == 403
    assert "Access denied" in blocked.json()["detail"]

    # Request via trusted local proxy with private hotspot IP -> allowed (200)
    allowed = await client.get(
        "/api/v1/network/status",
        headers={"X-Forwarded-For": "192.168.43.25"},
    )
    assert allowed.status_code == 200


def test_resolve_client_ip_ignores_spoofed_xff_from_untrusted_peer(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "trust_proxy_headers", True)
    monkeypatch.setattr(settings, "trusted_proxies", "127.0.0.1")

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": [(b"x-forwarded-for", b"192.168.43.50")],
        "client": ("198.51.100.42", 54321),
    }
    req = Request(scope)
    assert resolve_client_ip(req) == "198.51.100.42"


@pytest.mark.asyncio
async def test_local_auth_approval_heartbeat_and_blocking_flow(client):
    # 1. First user registers -> becomes Network Administrator
    r1 = await client.post(
        "/api/v1/auth/local/register",
        json={"full_name": "Host Admin", "email": "admin@lan.local", "password": "StrongPassword123!"},
    )
    assert r1.status_code == 201
    admin_data = r1.json()
    assert admin_data["status"] == "active"
    assert admin_data["profile"]["lan_role"] == "network_admin"
    admin_token = admin_data["access_token"]
    assert admin_token

    # 2. Second user registers -> pending_member, no token issued
    r2 = await client.post(
        "/api/v1/auth/local/register",
        json={"full_name": "Friend Bob", "email": "bob@lan.local", "password": "StrongPassword123!"},
    )
    assert r2.status_code == 201
    bob_data = r2.json()
    assert bob_data["status"] == "pending_approval"
    assert bob_data["access_token"] is None
    assert bob_data["profile"]["lan_role"] == "pending_member"
    bob_id = bob_data["profile"]["id"]

    # 3. Pending user cannot log in yet
    login_pending = await client.post(
        "/api/v1/auth/local/login",
        json={"email": "bob@lan.local", "password": "StrongPassword123!"},
    )
    assert login_pending.status_code == 403

    # 4. Admin views dashboard and sees Bob in pending_requests
    dash = await client.get(
        "/api/v1/network/admin/dashboard",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert dash.status_code == 200
    assert any(p["user_id"] == bob_id for p in dash.json()["pending_requests"])

    # 5. Admin approves Bob
    approve = await client.post(
        f"/api/v1/network/admin/members/{bob_id}/approve",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert approve.status_code == 200

    # 6. Bob logs in and sends heartbeat
    login_bob = await client.post(
        "/api/v1/auth/local/login",
        json={"email": "bob@lan.local", "password": "StrongPassword123!"},
    )
    assert login_bob.status_code == 200
    bob_token = login_bob.json()["access_token"]
    assert bob_token

    hb = await client.post("/api/v1/auth/heartbeat", headers={"Authorization": f"Bearer {bob_token}"})
    assert hb.status_code == 200

    # 7. Admin blocks Bob -> Bob's token is immediately rejected
    block = await client.post(
        f"/api/v1/network/admin/members/{bob_id}/block",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert block.status_code == 200

    me_blocked = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {bob_token}"})
    assert me_blocked.status_code == 403


@pytest.mark.asyncio
async def test_local_file_upload_download_and_traversal_protection(client, tmp_path: Path, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "storage_driver", "local")
    monkeypatch.setattr(settings, "local_upload_dir", str(tmp_path))

    # Register admin & create org
    r1 = await client.post(
        "/api/v1/auth/local/register",
        json={"full_name": "File Admin", "email": "files@lan.local", "password": "StrongPassword123!"},
    )
    token = r1.json()["access_token"]
    org_resp = await client.post(
        "/api/v1/organizations",
        json={"name": "LAN Org", "slug": "lan-org", "org_type": "community"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert org_resp.status_code == 201
    org_id = org_resp.json()["id"]

    # Upload with traversal filename -> sanitized
    up = await client.post(
        "/api/v1/resources/upload",
        headers={"Authorization": f"Bearer {token}", "X-Organization-Id": org_id},
        data={"title": "Notes", "visibility": "organization"},
        files={"file": ("../../secret.pdf", b"%PDF-1.4 hello lan", "application/pdf")},
    )
    assert up.status_code == 201
    res_data = up.json()
    assert res_data["storage_driver"] == "local"
    assert ".." not in res_data["file_name"]

    # Signed URL download succeeds
    signed = await client.get(
        f"/api/v1/resources/{res_data['id']}/signed-url",
        headers={"Authorization": f"Bearer {token}", "X-Organization-Id": org_id},
    )
    assert signed.status_code == 200
    dl_url = signed.json()["signed_url"]
    dl = await client.get(dl_url)
    assert dl.status_code == 200
    assert dl.content == b"%PDF-1.4 hello lan"

    # Invalid token is denied
    bad_dl = await client.get(f"/api/v1/resources/{res_data['id']}/file?token=invalid.token")
    assert bad_dl.status_code == 401
