# IntraSocial Backend Guide

The backend is a modular **FastAPI** application using **SQLAlchemy 2 (async)**, **Pydantic v2**, **Alembic**, **WebSockets**, **Redis**, and **Celery**.

## Directory Structure

```text
backend/app/
├── main.py                  # FastAPI app factory, CORS, SecurityHeadersMiddleware, /health, router registration
├── core/
│   ├── config.py            # Environment settings (no hardcoded secrets)
│   └── security.py          # SecurityHeadersMiddleware, sliding-window rate limiter, SupabaseJWTVerifier
├── database/
│   ├── session.py           # Async engine, session factory, apply_rls_context()
│   └── models.py            # SQLAlchemy 2 ORM models
├── auth/
│   ├── dependencies.py      # get_current_user, get_tenant_context, require_permission, require_platform_super_admin
│   ├── schemas.py           # Profile and session Pydantic schemas
│   └── router.py            # /api/v1/auth/* (profile, sessions, colleague lookup, follow/unfollow)
├── organizations/router.py  # /api/v1/organizations/* (orgs, settings, departments, members, invitations, roles, support grants)
├── social/router.py         # /api/v1/social/* (posts, feeds, comments, reactions, bookmarks, hashtags, shares, reports)
├── communities/router.py    # /api/v1/communities/* (CRUD, join/leave, member approvals, invitations)
├── messaging/
│   ├── hub.py               # RealtimeHub (WebSocket connections, presence, Redis Pub/Sub)
│   └── router.py            # /api/v1/messaging/* (conversations, messages, forwarding, blocking, /ws)
├── notifications/router.py  # /api/v1/notifications/* (inbox, mark read, preferences)
├── events/router.py         # /api/v1/events/* and /api/v1/polls/*
├── resources/
│   ├── storage.py           # StorageDriver (Supabase Storage / MinIO S3) + ClamAV scan hook
│   └── router.py            # /api/v1/resources/* (upload, list, signed-url, delete)
├── search/router.py         # /api/v1/search (tenant- and visibility-filtered search)
├── ai/router.py             # /api/v1/ai/* (RAG indexing/ask, content assistant, moderation queue, recommendations)
├── admin/router.py          # /api/v1/admin/* (org analytics, audit logs, platform overview)
├── security/audit.py        # record_audit_log() with automatic secret/content redaction
└── workers/celery_app.py    # Celery background worker configuration
```

## Request & Tenant Security Flow

1. `get_current_user` validates the Bearer JWT via `SupabaseJWTVerifier` (HS256 or JWKS) and binds PostgreSQL RLS claims (`SET LOCAL ROLE authenticated` + `request.jwt.claims`).
2. `get_tenant_context` reads `X-Organization-Id` or `X-Organization-Slug` and verifies active membership in `organization_members` on the server—client-supplied organization IDs or roles in request bodies are never trusted.
3. `require_permission("<key>")` checks the member's role permissions and logs denied attempts to `audit_logs`.

## Commands

```bash
cd intrasocial/backend
.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

Run backend tests from `intrasocial/`:
```bash
backend\.venv\Scripts\python.exe -m pytest tests/backend -v
```
