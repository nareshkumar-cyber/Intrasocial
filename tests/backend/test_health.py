import sys
from pathlib import Path
import pytest
from httpx import ASGITransport, AsyncClient

BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings
from app.main import app


@pytest.mark.asyncio
async def test_health_endpoint_reports_unconfigured_integrations(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("SUPABASE_URL", "")
    monkeypatch.setenv("SUPABASE_JWT_SECRET", "")
    monkeypatch.setenv("SUPABASE_JWKS_URL", "")
    get_settings.cache_clear()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["service"] == "intrasocial-backend"
    assert "integrations" in data
    assert data["integrations"]["database"] == "unconfigured"
    assert data["integrations"]["supabase_auth"] == "unconfigured"
    assert "X-Content-Type-Options" in resp.headers
    assert resp.headers["X-Frame-Options"] == "DENY"
    get_settings.cache_clear()
