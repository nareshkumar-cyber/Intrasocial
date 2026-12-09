from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select, text

from app.admin.router import router as admin_router
from app.ai.router import router as ai_router
from app.auth.router import router as auth_router
from app.communities.router import router as communities_router
from app.core.config import get_settings
from app.core.security import SecurityHeadersMiddleware
from app.events.router import router as events_router
from app.messaging.router import router as messaging_router
from app.network.middleware import PrivateNetworkAccessMiddleware
from app.network.router import router as network_router
from app.notifications.router import router as notifications_router
from app.organizations.router import router as organizations_router
from app.resources.router import router as resources_router
from app.search.router import router as search_router
from app.social.router import router as social_router

logger = logging.getLogger("intrasocial.startup")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    # Create missing tables for any configured database. `create_all` is
    # idempotent, so it is safe to run on every cold start (SQLite and Postgres).
    if settings.is_database_configured:
        from app.database import models as db_models
        from app.database.session import Base, get_engine, get_session_factory

        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        factory = get_session_factory()
        async with factory() as session:
            if session.bind is not None and session.bind.dialect.name == "postgresql":
                # Serialize first-boot seeding across concurrent serverless
                # instances so duplicate role/permission inserts cannot race.
                await session.execute(text("SELECT pg_advisory_xact_lock(918273645)"))
            existing_roles = (await session.execute(select(func.count(db_models.Role.id)))).scalar_one()
            if not existing_roles:
                roles = [
                    db_models.Role(name="Platform Super Admin", slug="super_admin", is_system=True, priority=1),
                    db_models.Role(name="Organization Admin", slug="org_admin", is_system=True, priority=10),
                    db_models.Role(name="Department Admin", slug="dept_admin", is_system=True, priority=20),
                    db_models.Role(name="Moderator", slug="moderator", is_system=True, priority=30),
                    db_models.Role(name="Faculty / Manager", slug="faculty_manager", is_system=True, priority=40),
                    db_models.Role(name="Normal Member", slug="member", is_system=True, priority=50),
                    db_models.Role(name="Guest", slug="guest", is_system=True, priority=90),
                ]
                session.add_all(roles)
                await session.flush()

                perm_keys = [
                    "org.manage", "dept.manage", "role.manage", "member.manage",
                    "community.manage_all", "content.moderate", "content.pin",
                    "content.announce", "event.manage", "resource.manage",
                    "ai.manage", "audit.view", "analytics.view",
                    "social.post", "messaging.use", "ai.query",
                ]
                perms = [db_models.Permission(key=k, category=k.split(".")[0]) for k in perm_keys]
                session.add_all(perms)
                await session.flush()

                # Grant all permissions to org_admin & super_admin, standard permissions to member
                member_keys = {"social.post", "messaging.use", "ai.query"}
                for role in roles:
                    if role.slug in ("super_admin", "org_admin"):
                        for p in perms:
                            session.add(db_models.RolePermission(role_id=role.id, permission_id=p.id))
                    elif role.slug == "member":
                        for p in perms:
                            if p.key in member_keys:
                                session.add(db_models.RolePermission(role_id=role.id, permission_id=p.id))
                await session.commit()
            else:
                # Ensure any newly added seed permissions exist in existing SQLite DBs
                existing_perm_keys = set(
                    (await session.execute(select(db_models.Permission.key))).scalars().all()
                )
                required_keys = [
                    "org.manage", "dept.manage", "role.manage", "member.manage",
                    "community.manage_all", "content.moderate", "content.pin",
                    "content.announce", "event.manage", "resource.manage",
                    "ai.manage", "audit.view", "analytics.view",
                    "social.post", "messaging.use", "ai.query",
                ]
                missing = [k for k in required_keys if k not in existing_perm_keys]
                if missing:
                    new_perms = [db_models.Permission(key=k, category=k.split(".")[0]) for k in missing]
                    session.add_all(new_perms)
                    await session.flush()
                    roles_map = {
                        r.slug: r
                        for r in (await session.execute(select(db_models.Role))).scalars().all()
                    }
                    member_keys = {"social.post", "messaging.use", "ai.query"}
                    for slug in ("super_admin", "org_admin"):
                        if slug in roles_map:
                            for p in new_perms:
                                session.add(db_models.RolePermission(role_id=roles_map[slug].id, permission_id=p.id))
                    if "member" in roles_map:
                        for p in new_perms:
                            if p.key in member_keys:
                                session.add(db_models.RolePermission(role_id=roles_map["member"].id, permission_id=p.id))
                    await session.commit()

    # Provision the reserved recovery administrator so a locked-out admin can
    # always be restored. Failures are logged instead of aborting startup.
    if settings.is_database_configured:
        from app.auth.fixer import ensure_fixer_account
        from app.database.session import get_session_factory

        try:
            factory = get_session_factory()
            async with factory() as session:
                await ensure_fixer_account(session)
                await session.commit()
        except Exception:
            logger.warning(
                "Reserved recovery administrator could not be provisioned.",
                exc_info=True,
            )

    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=f"{settings.app_name} API",
        version="0.2.0",
        docs_url="/api/docs" if settings.intrasocial_env != "production" else None,
        redoc_url="/api/redoc" if settings.intrasocial_env != "production" else None,
        lifespan=lifespan,
    )

    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(PrivateNetworkAccessMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1|10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+)(:\d+)?$|^https://[a-zA-Z0-9-]+\.vercel\.app$",
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Organization-Id",
            "X-Organization-Slug",
            "X-Device-Id",
            "X-Device-Name",
        ],
    )

    prefix = settings.api_v1_prefix
    app.include_router(auth_router, prefix=prefix)
    app.include_router(organizations_router, prefix=prefix)
    app.include_router(social_router, prefix=prefix)
    app.include_router(communities_router, prefix=prefix)
    app.include_router(messaging_router, prefix=prefix)
    app.include_router(notifications_router, prefix=prefix)
    app.include_router(events_router, prefix=prefix)
    app.include_router(resources_router, prefix=prefix)
    app.include_router(search_router, prefix=prefix)
    app.include_router(ai_router, prefix=prefix)
    app.include_router(admin_router, prefix=prefix)
    app.include_router(network_router, prefix=prefix)

    @app.get("/health", tags=["system"])
    @app.get("/api/health", tags=["system"])
    @app.get(f"{prefix}/health", tags=["system"])
    async def health_check():
        current = get_settings()
        return {
            "status": "ok",
            "service": "intrasocial-backend",
            "environment": current.intrasocial_env,
            "deployment_mode": current.deployment_mode,
            "integrations": {
                "database": "configured" if current.is_database_configured else "unconfigured",
                "supabase_auth": "configured" if current.is_supabase_auth_configured else "unconfigured",
                "redis": "configured" if current.is_redis_configured else "unconfigured",
                "storage": "configured" if current.is_storage_configured else "unconfigured",
                "ai_engine": "configured" if current.is_ai_engine_configured else "unconfigured",
            },
        }

    return app


app = create_app()
