import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, Optional
import httpx
import jwt
from fastapi import HTTPException, Request, Response, status
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import get_settings


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach hardened HTTP security headers to every response."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["X-XSS-Protection"] = "0"
        if request.url.scheme == "https":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response


class InMemoryRateLimiter:
    """Sliding-window rate limiter fallback when Redis is not configured."""

    def __init__(self) -> None:
        self._buckets: Dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int, window_seconds: int = 60) -> bool:
        now = time.monotonic()
        bucket = self._buckets[key]
        while bucket and bucket[0] <= now - window_seconds:
            bucket.popleft()
        if len(bucket) >= limit:
            return False
        bucket.append(now)
        return True


_memory_limiter = InMemoryRateLimiter()


async def enforce_rate_limit(key: str, limit: int, window_seconds: int = 60, redis_client: Any = None) -> None:
    """Enforce sliding-window rate limiting via Redis if available, else in-memory."""
    if redis_client is not None:
        now_ms = int(time.time() * 1000)
        window_ms = window_seconds * 1000
        pipe = redis_client.pipeline()
        pipe.zremrangebyscore(key, 0, now_ms - window_ms)
        pipe.zadd(key, {f"{now_ms}-{time.monotonic_ns()}": now_ms})
        pipe.zcard(key)
        pipe.expire(key, window_seconds)
        results = await pipe.execute()
        count = int(results[2])
        if count > limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please retry shortly.",
            )
        return

    if not _memory_limiter.check(key, limit=limit, window_seconds=window_seconds):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please retry shortly.",
        )


class SupabaseJWTVerifier:
    """Validates Supabase Auth JWTs via JWKS (RS256/ES256) or HMAC secret (HS256)."""

    def __init__(self) -> None:
        self._jwks_cache: Optional[Dict[str, Any]] = None
        self._jwks_fetched_at: float = 0.0

    async def _get_jwks(self, jwks_url: str) -> Dict[str, Any]:
        now = time.monotonic()
        if self._jwks_cache and (now - self._jwks_fetched_at) < 300:
            return self._jwks_cache
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(jwks_url)
            resp.raise_for_status()
            self._jwks_cache = resp.json()
            self._jwks_fetched_at = now
            return self._jwks_cache

    async def verify_token(self, token: str) -> Dict[str, Any]:
        settings = get_settings()
        try:
            unverified_header = jwt.get_unverified_header(token)
            alg = unverified_header.get("alg", "HS256")
            kid = unverified_header.get("kid")
        except jwt.PyJWTError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authorization token header.",
            ) from exc

        if kid == "intrasocial-local" and alg == "HS256":
            try:
                payload = jwt.decode(
                    token,
                    get_local_jwt_secret(),
                    algorithms=["HS256"],
                    audience=settings.jwt_audience,
                    issuer="intrasocial-local",
                )
            except jwt.ExpiredSignatureError as exc:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Authentication token has expired.",
                ) from exc
            except jwt.PyJWTError as exc:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid local authentication token.",
                ) from exc
            if not payload.get("sub"):
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token missing subject claim.")
            return payload

        if not settings.supabase_jwt_secret and not settings.supabase_jwks_url and not settings.supabase_url:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Authentication is not configured on this server.",
            )

        try:
            if alg.startswith("HS"):
                if not settings.supabase_jwt_secret:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Symmetric JWT verification is not configured.",
                    )
                payload = jwt.decode(
                    token,
                    settings.supabase_jwt_secret,
                    algorithms=[alg],
                    audience=settings.jwt_audience,
                )
            else:
                jwks_url = settings.supabase_jwks_url or f"{settings.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"
                jwks = await self._get_jwks(jwks_url)
                kid = unverified_header.get("kid")
                keys = jwks.get("keys", [])
                matching_key = next((k for k in keys if k.get("kid") == kid), None)
                if not matching_key:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Signing key not found in JWKS.",
                    )
                public_key = jwt.algorithms.RSAAlgorithm.from_jwk(matching_key) if matching_key.get("kty") == "RSA" else jwt.algorithms.ECAlgorithm.from_jwk(matching_key)
                payload = jwt.decode(
                    token,
                    public_key,
                    algorithms=[alg],
                    audience=settings.jwt_audience,
                )
        except HTTPException:
            raise
        except jwt.ExpiredSignatureError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication token has expired.",
            ) from exc
        except jwt.PyJWTError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication token.",
            ) from exc

        if not payload.get("sub"):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token missing subject claim.",
            )
        return payload


_EPHEMERAL_LOCAL_SECRET = secrets.token_hex(32)


def get_local_jwt_secret() -> str:
    settings = get_settings()
    if settings.local_jwt_secret and "CHANGE_ME" not in settings.local_jwt_secret:
        return settings.local_jwt_secret
    if settings.internal_service_secret and "CHANGE_ME" not in settings.internal_service_secret:
        return settings.internal_service_secret
    return _EPHEMERAL_LOCAL_SECRET


def hash_password(password: str) -> str:
    """Hash password with PBKDF2-HMAC-SHA256 and a random 16-byte salt."""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 260_000)
    return f"pbkdf2_sha256$260000${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: Optional[str]) -> bool:
    if not stored_hash or not stored_hash.startswith("pbkdf2_sha256$"):
        return False
    try:
        _, iters_s, salt_hex, digest_hex = stored_hash.split("$", 3)
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iters_s),
        )
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


def issue_local_access_token(user_id: str, email: str, full_name: str, lan_role: str) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=settings.local_token_expiry_minutes)
    payload = {
        "sub": user_id,
        "email": email,
        "aud": settings.jwt_audience,
        "iss": "intrasocial-local",
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "user_metadata": {"full_name": full_name, "lan_role": lan_role},
    }
    return jwt.encode(
        payload,
        get_local_jwt_secret(),
        algorithm="HS256",
        headers={"kid": "intrasocial-local"},
    )


jwt_verifier = SupabaseJWTVerifier()
