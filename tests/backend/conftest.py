import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.auth.dependencies import get_rls_db_session
from app.core.config import get_settings
from app.database.models import Permission, Role, RolePermission
from app.database.session import Base
from app.main import app

TEST_JWT_SECRET = "test-only-ephemeral-signing-key-not-for-production-32bytes"


def make_test_jwt(user_id: uuid.UUID, email: str, full_name: str = "Test User", expired: bool = False) -> str:
    now = datetime.now(timezone.utc)
    exp = now - timedelta(minutes=5) if expired else now + timedelta(hours=1)
    payload = {
        "sub": str(user_id),
        "email": email,
        "aud": "authenticated",
        "role": "authenticated",
        "user_metadata": {"full_name": full_name},
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    return jwt.encode(payload, TEST_JWT_SECRET, algorithm="HS256")


@pytest_asyncio.fixture
async def db_session_factory(tmp_path):
    db_file = tmp_path / "test_intrasocial.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False, autoflush=False)

    async with factory() as session:
        roles = {
            "platform_super_admin": Role(id=uuid.UUID("10000000-0000-0000-0000-000000000001"), name="Platform Super Admin", slug="platform_super_admin", is_system=True, priority=1),
            "org_admin": Role(id=uuid.UUID("10000000-0000-0000-0000-000000000002"), name="Organization Admin", slug="org_admin", is_system=True, priority=10),
            "dept_admin": Role(id=uuid.UUID("10000000-0000-0000-0000-000000000003"), name="Department Admin", slug="dept_admin", is_system=True, priority=20),
            "moderator": Role(id=uuid.UUID("10000000-0000-0000-0000-000000000004"), name="Moderator", slug="moderator", is_system=True, priority=30),
            "faculty_manager": Role(id=uuid.UUID("10000000-0000-0000-0000-000000000005"), name="Faculty / Manager", slug="faculty_manager", is_system=True, priority=40),
            "member": Role(id=uuid.UUID("10000000-0000-0000-0000-000000000006"), name="Normal Member", slug="member", is_system=True, priority=50),
            "guest": Role(id=uuid.UUID("10000000-0000-0000-0000-000000000007"), name="Guest", slug="guest", is_system=True, priority=90),
        }
        session.add_all(roles.values())

        perm_keys = [
            "org.manage", "dept.manage", "role.manage", "member.manage",
            "community.manage_all", "content.moderate", "content.pin",
            "content.announce", "event.manage", "resource.manage",
            "ai.manage", "audit.view", "analytics.view",
            "social.post", "messaging.use", "ai.query",
        ]
        perms = {k: Permission(key=k, category="core", description=k) for k in perm_keys}
        session.add_all(perms.values())
        await session.flush()

        for p in perms.values():
            session.add(RolePermission(role_id=roles["org_admin"].id, permission_id=p.id))
        for k in ("social.post", "messaging.use", "ai.query"):
            session.add(RolePermission(role_id=roles["member"].id, permission_id=perms[k].id))
        await session.commit()

    yield factory
    await engine.dispose()


@pytest_asyncio.fixture
async def client(db_session_factory, monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example-test.supabase.co")
    monkeypatch.setenv("SUPABASE_JWT_SECRET", TEST_JWT_SECRET)
    monkeypatch.setenv("JWT_AUDIENCE", "authenticated")
    monkeypatch.setenv("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
    # Keep auth-flow tests deterministic regardless of the developer's local .env.
    monkeypatch.setenv("AUTO_APPROVE_MEMBERS", "false")
    monkeypatch.setenv("ALLOW_FIRST_USER_ADMIN", "true")
    get_settings.cache_clear()

    async def _override_db():
        async with db_session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_rls_db_session] = _override_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()
    get_settings.cache_clear()
