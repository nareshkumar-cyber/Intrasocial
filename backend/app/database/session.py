import json
from typing import Any, AsyncGenerator, Dict, Optional
from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


_engine: Optional[AsyncEngine] = None
_session_factory: Optional[async_sessionmaker[AsyncSession]] = None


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
                settings.database_url,
                pool_size=20,
                max_overflow=10,
                pool_pre_ping=True,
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
    if dialect != "postgresql":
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
