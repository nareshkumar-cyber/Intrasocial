import uuid
from datetime import datetime, timedelta, timezone
import pytest

from app.core.security import enforce_rate_limit
from fastapi import HTTPException
from tests.backend.conftest import make_test_jwt


@pytest.mark.asyncio
async def test_communities_events_search_and_rate_limiter(client):
    admin_id = uuid.uuid4()
    member_id = uuid.uuid4()
    tok_admin = make_test_jwt(admin_id, "admin@campus.edu", "Prof Admin")
    tok_member = make_test_jwt(member_id, "student@campus.edu", "Student Member")

    org_res = await client.post(
        "/api/v1/organizations",
        headers={"Authorization": f"Bearer {tok_admin}"},
        json={"name": "Tech Campus", "slug": "tech-campus", "org_type": "college"},
    )
    assert org_res.status_code == 201
    org_id = org_res.json()["id"]

    inv = await client.post(
        "/api/v1/organizations/current/invitations",
        headers={"Authorization": f"Bearer {tok_admin}", "X-Organization-Id": org_id},
        json={"email": "student@campus.edu", "role_slug": "member"},
    )
    await client.post(
        f"/api/v1/organizations/invitations/accept?token={inv.json()['invite_token']}",
        headers={"Authorization": f"Bearer {tok_member}"},
    )

    # Private community invisible to non-member, visible after approval
    comm_res = await client.post(
        "/api/v1/communities",
        headers={"Authorization": f"Bearer {tok_admin}", "X-Organization-Id": org_id},
        json={
            "name": "Cybersecurity Research",
            "slug": "cyber-research",
            "description": "Private security lab",
            "visibility": "private",
            "join_policy": "approval_required",
        },
    )
    assert comm_res.status_code == 201
    comm_id = comm_res.json()["id"]

    list_before = await client.get(
        "/api/v1/communities",
        headers={"Authorization": f"Bearer {tok_member}", "X-Organization-Id": org_id},
    )
    assert all(c["id"] != comm_id for c in list_before.json())

    # Join request -> pending -> admin approves -> member sees community
    join_req = await client.post(
        f"/api/v1/communities/{comm_id}/join",
        headers={"Authorization": f"Bearer {tok_member}", "X-Organization-Id": org_id},
    )
    assert join_req.status_code == 200
    assert join_req.json()["status"] == "pending"

    approve = await client.patch(
        f"/api/v1/communities/{comm_id}/members/{member_id}",
        headers={"Authorization": f"Bearer {tok_admin}", "X-Organization-Id": org_id},
        json={"status": "active"},
    )
    assert approve.status_code == 200
    assert approve.json()["status"] == "active"

    list_after = await client.get(
        "/api/v1/communities",
        headers={"Authorization": f"Bearer {tok_member}", "X-Organization-Id": org_id},
    )
    assert any(c["id"] == comm_id for c in list_after.json())

    # Events capacity & waitlist
    start = datetime.now(timezone.utc) + timedelta(days=2)
    end = start + timedelta(hours=2)
    ev = await client.post(
        "/api/v1/events",
        headers={"Authorization": f"Bearer {tok_admin}", "X-Organization-Id": org_id},
        json={
            "title": "Zero-Trust Workshop",
            "description": "Hands-on RLS lab",
            "location": "Lab 101",
            "start_time": start.isoformat(),
            "end_time": end.isoformat(),
            "max_participants": 1,
        },
    )
    assert ev.status_code == 201
    ev_id = ev.json()["id"]

    r1 = await client.post(
        f"/api/v1/events/{ev_id}/register",
        headers={"Authorization": f"Bearer {tok_admin}", "X-Organization-Id": org_id},
    )
    assert r1.json()["status"] == "registered"

    r2 = await client.post(
        f"/api/v1/events/{ev_id}/register",
        headers={"Authorization": f"Bearer {tok_member}", "X-Organization-Id": org_id},
    )
    assert r2.json()["status"] == "waitlisted"

    # Search finds event and community
    sr = await client.get(
        "/api/v1/search?q=Zero-Trust",
        headers={"Authorization": f"Bearer {tok_member}", "X-Organization-Id": org_id},
    )
    assert sr.status_code == 200
    assert len(sr.json()["results"]["events"]) == 1

    # Rate limiter test
    rl_key = f"test:rl:{uuid.uuid4()}"
    await enforce_rate_limit(rl_key, limit=2, window_seconds=60)
    await enforce_rate_limit(rl_key, limit=2, window_seconds=60)
    with pytest.raises(HTTPException) as exc:
        await enforce_rate_limit(rl_key, limit=2, window_seconds=60)
    assert exc.value.status_code == 429
