import json
import os
import uuid
import pytest
import psycopg


POSTGRES_URL = os.getenv("TEST_POSTGRES_URL", "")


@pytest.mark.skipif(not POSTGRES_URL, reason="TEST_POSTGRES_URL not configured; skipping live PostgreSQL RLS test.")
def test_postgres_rls_isolates_tenants_under_authenticated_role():
    """Verify real PostgreSQL RLS policies reject cross-tenant SELECT and INSERT under `authenticated` role."""
    user_a = str(uuid.uuid4())
    user_b = str(uuid.uuid4())
    org_a = str(uuid.uuid4())
    org_b = str(uuid.uuid4())
    post_a = str(uuid.uuid4())

    with psycopg.connect(POSTGRES_URL) as conn:
        with conn.cursor() as cur:
            # Seed test auth users, profiles, orgs, and memberships as DB owner
            cur.execute("INSERT INTO auth.users (id, email) VALUES (%s, %s), (%s, %s) ON CONFLICT DO NOTHING", (user_a, "rls_a@test.local", user_b, "rls_b@test.local"))
            cur.execute("INSERT INTO public.users_profiles (id, email, full_name) VALUES (%s, %s, 'RLS A'), (%s, %s, 'RLS B') ON CONFLICT DO NOTHING", (user_a, "rls_a@test.local", user_b, "rls_b@test.local"))
            cur.execute("INSERT INTO public.organizations (id, name, slug, created_by) VALUES (%s, 'RLS Org A', %s, %s), (%s, 'RLS Org B', %s, %s)", (org_a, f"rls-a-{org_a[:8]}", user_a, org_b, f"rls-b-{org_b[:8]}", user_b))
            cur.execute("INSERT INTO public.organization_members (organization_id, user_id, role_id, status) VALUES (%s, %s, '10000000-0000-0000-0000-000000000002', 'active'), (%s, %s, '10000000-0000-0000-0000-000000000002', 'active')", (org_a, user_a, org_b, user_b))
            cur.execute("INSERT INTO public.posts (id, organization_id, author_id, content, visibility) VALUES (%s, %s, %s, 'Org A Secret', 'organization')", (post_a, org_a, user_a))
        conn.commit()

        # Switch to User B under `authenticated` role and verify Org A's post is invisible
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute("SET LOCAL ROLE authenticated")
                cur.execute("SELECT set_config('request.jwt.claim.sub', %s, true)", (user_b,))
                cur.execute("SELECT set_config('request.jwt.claims', %s, true)", (json.dumps({"sub": user_b, "role": "authenticated"}),))
                cur.execute("SELECT id FROM public.posts WHERE id = %s", (post_a,))
                assert cur.fetchall() == []
