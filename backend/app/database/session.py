import json
from typing import Any, AsyncGenerator, Dict, Optional
from urllib.parse import parse_qsl, urlencode

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


_engine: Optional[AsyncEngine] = None
_session_factory: Optional[async_sessionmaker[AsyncSession]] = None


def _prepare_database_url(raw_url: str) -> str:
    """Normalize provider URLs (Neon/Supabase/Heroku) for SQLAlchemy + asyncpg.

    - ``postgres://`` / ``postgresql://`` become ``postgresql+asyncpg://``.
    - libpq ``sslmode`` (e.g. Neon's ``?sslmode=require``) becomes asyncpg's ``ssl``.
    """
    if raw_url.startswith("postgres://"):
        raw_url = "postgresql+asyncpg://" + raw_url[len("postgres://"):]
    elif raw_url.startswith("postgresql://"):
        raw_url = "postgresql+asyncpg://" + raw_url[len("postgresql://"):]

    try:
        url = make_url(raw_url)
    except Exception:
        return raw_url
    if url.drivername not in ("postgresql+asyncpg",):
        return raw_url

    query = dict(parse_qsl(url.query, keep_blank_values=True)) if isinstance(url.query, str) else dict(url.query)
    sslmode = query.pop("sslmode", None)
    if sslmode and "ssl" not in query:
        query["ssl"] = sslmode
    query.pop("channel_binding", None)
    return url.set(query=query).render_as_string(hide_password=False)


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        settings = get_settings()
        if not settings.is_database_configured:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database is not configured. Set DATABASE_URL in environment.",
            )
        if settings.database_url.startswith("sqlite"):
            _engine = create_async_engine(settings.database_url)
        else:
            _engine = create_async_engine(
                _prepare_database_url(settings.database_url),
                pool_size=5,
                max_overflow=5,
                pool_recycle=1800,
                pool_pre_ping=True,
                # Neon's pooled endpoint uses PgBouncer, which cannot reuse
                # asyncpg prepared statements. Disable the statement cache.
                connect_args={"statement_cache_size": 0},
            )
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
    return _session_factory


async def apply_rls_context(session: AsyncSession, user_id: str, claims: Optional[Dict[str, Any]] = None) -> None:
    """Bind Supabase-compatible JWT claims and `authenticated` role to the active Postgres transaction."""
    dialect = session.bind.dialect.name if session.bind else ""
    settings = get_settings()
    # Plain Postgres (e.g. Neon) has no `authenticated` role or RLS policies;
    # only bind the Supabase context when it is explicitly enabled.
    if dialect != "postgresql" or not settings.rls_enabled:
        return
    claims_payload = dict(claims or {})
    claims_payload["sub"] = str(user_id)
    claims_payload.setdefault("role", "authenticated")
    await session.execute(text("SET LOCAL ROLE authenticated"))
    await session.execute(
        text("SELECT set_config('request.jwt.claim.sub', :sub, true)"),
        {"sub": str(user_id)},
    )
    await session.execute(
        text("SELECT set_config('request.jwt.claims', :claims_json, true)"),
        {"claims_json": json.dumps(claims_payload)},
    )


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Raw transactional session (used prior to user auth binding or in system/worker paths)."""
    factory = get_session_factory()
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
