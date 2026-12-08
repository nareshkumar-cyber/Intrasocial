import uuid
from datetime import datetime, timedelta, timezone
import pytest

from tests.backend.conftest import make_test_jwt


@pytest.mark.asyncio
async def test_jwt_validation_rejects_missing_tampered_and_expired(client):
    r_missing = await client.get("/api/v1/auth/me")
    assert r_missing.status_code == 401

    r_tampered = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer invalid.jwt.token"},
    )
    assert r_tampered.status_code == 401

    expired_token = make_test_jwt(uuid.uuid4(), "expired@org.test", expired=True)
    r_expired = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert r_expired.status_code == 401


@pytest.mark.asyncio
async def test_multi_tenant_isolation_rbac_social_polls_and_rag_acl(client):
    user_a_id = uuid.uuid4()
    user_b_id = uuid.uuid4()
    user_c_id = uuid.uuid4()  # Member invited to Org A

    tok_a = make_test_jwt(user_a_id, "alice@orga.edu", "Alice Admin")
    tok_b = make_test_jwt(user_b_id, "bob@orgb.com", "Bob OrgB")
    tok_c = make_test_jwt(user_c_id, "carol@orga.edu", "Carol Member")

    # 1. Alice creates Org A; Bob creates Org B
    res_org_a = await client.post(
        "/api/v1/organizations",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={"name": "Org Alpha", "slug": "org-alpha", "org_type": "university"},
    )
    assert res_org_a.status_code == 201
    org_a_id = res_org_a.json()["id"]

    res_org_b = await client.post(
        "/api/v1/organizations",
        headers={"Authorization": f"Bearer {tok_b}"},
        json={"name": "Org Beta", "slug": "org-beta", "org_type": "company"},
    )
    assert res_org_b.status_code == 201
    org_b_id = res_org_b.json()["id"]

    # 2. Cross-tenant access must be denied (Bob tries to read Org Alpha feed)
    r_cross = await client.get(
        "/api/v1/social/feed",
        headers={"Authorization": f"Bearer {tok_b}", "X-Organization-Id": org_a_id},
    )
    assert r_cross.status_code == 403

    # 3. Alice invites Carol as a Normal Member into Org Alpha
    inv_res = await client.post(
        "/api/v1/organizations/current/invitations",
        headers={"Authorization": f"Bearer {tok_a}", "X-Organization-Id": org_a_id},
        json={"email": "carol@orga.edu", "role_slug": "member"},
    )
    assert inv_res.status_code == 201
    invite_token = inv_res.json()["invite_token"]

    accept_res = await client.post(
        f"/api/v1/organizations/invitations/accept?token={invite_token}",
        headers={"Authorization": f"Bearer {tok_c}"},
    )
    assert accept_res.status_code == 200
    assert accept_res.json()["id"] == org_a_id

    # 4. RBAC: Normal Member Carol cannot access Org Admin analytics or settings mutation
    r_rbac_deny = await client.get(
        "/api/v1/admin/org/analytics",
        headers={"Authorization": f"Bearer {tok_c}", "X-Organization-Id": org_a_id},
    )
    assert r_rbac_deny.status_code == 403

    # 5. Visibility enforcement: Alice creates a private post and an org-wide post
    p_priv = await client.post(
        "/api/v1/social/posts",
        headers={"Authorization": f"Bearer {tok_a}", "X-Organization-Id": org_a_id},
        json={"title": "Secret Draft", "content": "Private admin note", "visibility": "private"},
    )
    assert p_priv.status_code == 201
    priv_id = p_priv.json()["id"]

    p_pub = await client.post(
        "/api/v1/social/posts",
        headers={"Authorization": f"Bearer {tok_a}", "X-Organization-Id": org_a_id},
        json={"title": "Welcome", "content": "Hello #CampusLife", "visibility": "organization"},
    )
    assert p_pub.status_code == 201
    pub_id = p_pub.json()["id"]

    # Carol sees org-wide post but NOT Alice's private post
    feed_c = await client.get(
        "/api/v1/social/feed",
        headers={"Authorization": f"Bearer {tok_c}", "X-Organization-Id": org_a_id},
    )
    assert feed_c.status_code == 200
    ids_c = [p["id"] for p in feed_c.json()]
    assert pub_id in ids_c
    assert priv_id not in ids_c

    # Carol reacts and comments on org-wide post
    r_react = await client.post(
        f"/api/v1/social/posts/{pub_id}/reactions",
        headers={"Authorization": f"Bearer {tok_c}", "X-Organization-Id": org_a_id},
        json={"reaction_type": "celebrate"},
    )
    assert r_react.status_code == 200
    assert r_react.json()["likes_count"] == 1

    r_comment = await client.post(
        f"/api/v1/social/posts/{pub_id}/comments",
        headers={"Authorization": f"Bearer {tok_c}", "X-Organization-Id": org_a_id},
        json={"content": "Excited to join!"},
    )
    assert r_comment.status_code == 201

    # 6. Cross-organization messaging must fail
    r_cross_chat = await client.post(
        "/api/v1/messaging/conversations",
        headers={"Authorization": f"Bearer {tok_a}", "X-Organization-Id": org_a_id},
        json={"conversation_type": "direct", "member_user_ids": [str(user_b_id)]},
    )
    assert r_cross_chat.status_code == 403

    # Same-org messaging succeeds
    r_chat = await client.post(
        "/api/v1/messaging/conversations",
        headers={"Authorization": f"Bearer {tok_a}", "X-Organization-Id": org_a_id},
        json={"conversation_type": "direct", "member_user_ids": [str(user_c_id)]},
    )
    assert r_chat.status_code == 201
    conv_id = r_chat.json()["id"]

    r_msg = await client.post(
        f"/api/v1/messaging/conversations/{conv_id}/messages",
        headers={"Authorization": f"Bearer {tok_a}", "X-Organization-Id": org_a_id},
        json={"content": "Welcome to Org Alpha, Carol!"},
    )
    assert r_msg.status_code == 201

    # 7. Polls: single-choice and duplicate-vote prevention
    r_poll = await client.post(
        "/api/v1/polls",
        headers={"Authorization": f"Bearer {tok_a}", "X-Organization-Id": org_a_id},
        json={"question": "Preferred workshop day?", "options": ["Wednesday", "Friday"], "allow_multiple_choices": False},
    )
    assert r_poll.status_code == 201
    poll_id = r_poll.json()["id"]
    opt_id = r_poll.json()["options"][0]["id"]

    v1 = await client.post(
        f"/api/v1/polls/{poll_id}/vote",
        headers={"Authorization": f"Bearer {tok_c}", "X-Organization-Id": org_a_id},
        json={"option_ids": [opt_id]},
    )
    assert v1.status_code == 200
    assert v1.json()["total_votes"] == 1

    v_dup = await client.post(
        f"/api/v1/polls/{poll_id}/vote",
        headers={"Authorization": f"Bearer {tok_c}", "X-Organization-Id": org_a_id},
        json={"option_ids": [opt_id]},
    )
    assert v_dup.status_code == 409

    # 8. RAG Security: private knowledge indexed by Alice cannot be retrieved by Carol or Bob
    idx_priv = await client.post(
        "/api/v1/ai/knowledge/index",
        headers={"Authorization": f"Bearer {tok_a}", "X-Organization-Id": org_a_id},
        json={
            "source_type": "resource",
            "source_id": str(uuid.uuid4()),
            "title": "Executive Salary Sheet",
            "text_content": "Confidential salary adjustment details for Q4.",
            "visibility": "private",
        },
    )
    assert idx_priv.status_code == 200

    idx_org = await client.post(
        "/api/v1/ai/knowledge/index",
        headers={"Authorization": f"Bearer {tok_a}", "X-Organization-Id": org_a_id},
        json={
            "source_type": "announcement",
            "source_id": str(uuid.uuid4()),
            "title": "AI Workshop Schedule",
            "text_content": "The AI Workshop on RAG pipelines is held every Thursday at 3 PM.",
            "visibility": "organization",
        },
    )
    assert idx_org.status_code == 200

    ask_c = await client.post(
        "/api/v1/ai/assistant/ask",
        headers={"Authorization": f"Bearer {tok_c}", "X-Organization-Id": org_a_id},
        json={"question": "What is in the confidential salary adjustment details or AI workshop?"},
    )
    assert ask_c.status_code == 200
    cited_titles = [c["source_title"] for c in ask_c.json()["citations"]]
    assert "Executive Salary Sheet" not in cited_titles
    assert "AI Workshop Schedule" in cited_titles

    # Bob in Org B gets zero citations from Org Alpha
    ask_b = await client.post(
        "/api/v1/ai/assistant/ask",
        headers={"Authorization": f"Bearer {tok_b}", "X-Organization-Id": org_b_id},
        json={"question": "AI Workshop Schedule"},
    )
    assert ask_b.status_code == 200
    assert ask_b.json()["citations"] == []

    # 9. Admin analytics works for Alice (Org Admin)
    r_analytics = await client.get(
        "/api/v1/admin/org/analytics",
        headers={"Authorization": f"Bearer {tok_a}", "X-Organization-Id": org_a_id},
    )
    assert r_analytics.status_code == 200
    assert r_analytics.json()["total_users"] == 2
    assert r_analytics.json()["total_posts"] == 2
    assert r_analytics.json()["total_messages"] == 1
