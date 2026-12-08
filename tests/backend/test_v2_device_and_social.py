import pytest

from app.core.config import get_settings


@pytest.mark.asyncio
async def test_v2_device_authorization_approve_block_revoke(client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "require_device_approval", True)
    monkeypatch.setattr(settings, "auto_approve_devices", False)

    # 1. Register first user (Network Admin) and their device -> auto-approved
    r_admin = await client.post(
        "/api/v1/auth/local/register",
        json={"full_name": "Net Admin", "email": "netadmin@v2.local", "password": "StrongPassword123!"},
    )
    assert r_admin.status_code == 201
    admin_token = r_admin.json()["access_token"]

    reg_admin_dev = await client.post(
        "/api/v1/network/devices/register",
        headers={"Authorization": f"Bearer {admin_token}", "X-Device-Id": "admin-laptop-01"},
        json={"device_identifier": "admin-laptop-01", "device_name": "Admin Laptop", "device_type": "desktop"},
    )
    assert reg_admin_dev.status_code == 200
    assert reg_admin_dev.json()["status"] == "approved"

    # 2. Register second user & approve membership
    r_user = await client.post(
        "/api/v1/auth/local/register",
        json={"full_name": "Alice Phone", "email": "alice@v2.local", "password": "StrongPassword123!"},
    )
    alice_id = r_user.json()["profile"]["id"]
    await client.post(
        f"/api/v1/network/admin/members/{alice_id}/approve",
        headers={"Authorization": f"Bearer {admin_token}", "X-Device-Id": "admin-laptop-01"},
    )
    login_alice = await client.post(
        "/api/v1/auth/local/login",
        json={"email": "alice@v2.local", "password": "StrongPassword123!"},
    )
    alice_token = login_alice.json()["access_token"]

    # 3. Alice accesses with an unapproved device -> registered as pending, blocked on protected route
    pending_try = await client.post(
        "/api/v1/auth/heartbeat",
        headers={"Authorization": f"Bearer {alice_token}", "X-Device-Id": "alice-phone-99"},
    )
    assert pending_try.status_code == 403
    assert "pending" in pending_try.json()["detail"].lower()

    # 4. Admin checks dashboard -> sees pending device, approves it
    dash = await client.get(
        "/api/v1/network/admin/dashboard",
        headers={"Authorization": f"Bearer {admin_token}", "X-Device-Id": "admin-laptop-01"},
    )
    assert dash.status_code == 200
    assert dash.json()["pending_devices_count"] >= 1
    alice_dev = next(d for d in dash.json()["devices"] if d["device_identifier"] == "alice-phone-99")

    app_dev = await client.post(
        f"/api/v1/network/admin/devices/{alice_dev['device_id']}/approve",
        headers={"Authorization": f"Bearer {admin_token}", "X-Device-Id": "admin-laptop-01"},
    )
    assert app_dev.status_code == 200
    assert app_dev.json()["status"] == "approved"

    # 5. Alice's device now succeeds
    ok_hb = await client.post(
        "/api/v1/auth/heartbeat",
        headers={"Authorization": f"Bearer {alice_token}", "X-Device-Id": "alice-phone-99"},
    )
    assert ok_hb.status_code == 200

    # 6. Admin blocks Alice's device -> immediately denied
    blk = await client.post(
        f"/api/v1/network/admin/devices/{alice_dev['device_id']}/block",
        headers={"Authorization": f"Bearer {admin_token}", "X-Device-Id": "admin-laptop-01"},
    )
    assert blk.status_code == 200
    blocked_try = await client.post(
        "/api/v1/auth/heartbeat",
        headers={"Authorization": f"Bearer {alice_token}", "X-Device-Id": "alice-phone-99"},
    )
    assert blocked_try.status_code == 403


@pytest.mark.asyncio
async def test_v2_social_ownership_unlike_duplicate_comment_and_dedup_online_count(client):
    # Register Admin & create org
    r1 = await client.post(
        "/api/v1/auth/local/register",
        json={"full_name": "Owner One", "email": "owner@v2.edu", "password": "StrongPassword123!"},
    )
    token1 = r1.json()["access_token"]
    org = await client.post(
        "/api/v1/organizations",
        json={"name": "V2 LAN", "slug": "v2-lan", "org_type": "community"},
        headers={"Authorization": f"Bearer {token1}"},
    )
    org_id = org.json()["id"]
    invite = await client.post(
        "/api/v1/organizations/current/invitations",
        json={"email": "peer@v2.edu", "role_slug": "member"},
        headers={"Authorization": f"Bearer {token1}", "X-Organization-Id": org_id},
    )
    assert invite.status_code == 201
    inv_token = invite.json()["invite_token"]

    # Register Member 2, approve LAN membership, join org
    r2 = await client.post(
        "/api/v1/auth/local/register",
        json={"full_name": "Peer Two", "email": "peer@v2.edu", "password": "StrongPassword123!"},
    )
    peer_id = r2.json()["profile"]["id"]
    await client.post(
        f"/api/v1/network/admin/members/{peer_id}/approve",
        headers={"Authorization": f"Bearer {token1}"},
    )
    token2 = (
        await client.post(
            "/api/v1/auth/local/login",
            json={"email": "peer@v2.edu", "password": "StrongPassword123!"},
        )
    ).json()["access_token"]
    acc = await client.post(
        f"/api/v1/organizations/invitations/accept?token={inv_token}",
        headers={"Authorization": f"Bearer {token2}"},
    )
    assert acc.status_code == 200

    # Owner creates a post
    p = await client.post(
        "/api/v1/social/posts",
        json={"content": "Real post on V2 LAN #intrasocial", "post_type": "text", "visibility": "organization"},
        headers={"Authorization": f"Bearer {token1}", "X-Organization-Id": org_id},
    )
    assert p.status_code == 201
    post_id = p.json()["id"]

    # Owner edits post
    ed1 = await client.patch(
        f"/api/v1/social/posts/{post_id}",
        json={"content": "Updated real post"},
        headers={"Authorization": f"Bearer {token1}", "X-Organization-Id": org_id},
    )
    assert ed1.status_code == 200
    assert ed1.json()["is_edited"] is True

    # Peer cannot edit Owner's post
    ed2 = await client.patch(
        f"/api/v1/social/posts/{post_id}",
        json={"content": "Hacked"},
        headers={"Authorization": f"Bearer {token2}", "X-Organization-Id": org_id},
    )
    assert ed2.status_code == 403

    # Peer likes & unlikes (no duplicate likes)
    like = await client.post(
        f"/api/v1/social/posts/{post_id}/reactions",
        json={"reaction_type": "like"},
        headers={"Authorization": f"Bearer {token2}", "X-Organization-Id": org_id},
    )
    assert like.status_code == 200
    assert like.json()["likes_count"] == 1

    unlike = await client.post(
        f"/api/v1/social/posts/{post_id}/reactions",
        json={"reaction_type": "like"},
        headers={"Authorization": f"Bearer {token2}", "X-Organization-Id": org_id},
    )
    assert unlike.status_code == 200
    assert unlike.json()["likes_count"] == 0

    # Duplicate comment guard
    c1 = await client.post(
        f"/api/v1/social/posts/{post_id}/comments",
        json={"content": "Nice update!"},
        headers={"Authorization": f"Bearer {token2}", "X-Organization-Id": org_id},
    )
    assert c1.status_code == 201
    c_dup = await client.post(
        f"/api/v1/social/posts/{post_id}/comments",
        json={"content": "Nice update!"},
        headers={"Authorization": f"Bearer {token2}", "X-Organization-Id": org_id},
    )
    assert c_dup.status_code == 409

    # Owner deletes post
    del_resp = await client.delete(
        f"/api/v1/social/posts/{post_id}",
        headers={"Authorization": f"Bearer {token1}", "X-Organization-Id": org_id},
    )
    assert del_resp.status_code == 204

    # Online count deduplication when Owner opens 2 sessions/tabs (Owner + Peer = 2, not 3)
    await client.post("/api/v1/auth/local/login", json={"email": "owner@v2.edu", "password": "StrongPassword123!"})
    await client.post("/api/v1/auth/heartbeat", headers={"Authorization": f"Bearer {token1}", "X-Device-Id": "tab-1"})
    await client.post("/api/v1/auth/heartbeat", headers={"Authorization": f"Bearer {token1}", "X-Device-Id": "tab-2"})
    dash = await client.get("/api/v1/network/admin/dashboard", headers={"Authorization": f"Bearer {token1}"})
    assert dash.status_code == 200
    assert dash.json()["connected_users_count"] == 2
    assert dash.json()["total_registered_members"] == 2

    # When Peer disconnects/logs out, online count drops to 1
    await client.post("/api/v1/auth/local/logout", headers={"Authorization": f"Bearer {token2}"})
    dash2 = await client.get("/api/v1/network/admin/dashboard", headers={"Authorization": f"Bearer {token1}"})
    assert dash2.status_code == 200
    assert dash2.json()["connected_users_count"] == 1
