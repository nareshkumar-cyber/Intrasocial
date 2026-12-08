import uuid
from typing import Any, Dict, Optional
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import AuditLog

REDACTED_KEYS = {
    "password",
    "token",
    "access_token",
    "refresh_token",
    "secret",
    "authorization",
    "content",
    "message_body",
    "body",
    "private_key",
}


def sanitize_metadata(metadata: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Strip sensitive keys so private message contents or tokens never hit audit logs."""
    if not metadata:
        return {}
    clean: Dict[str, Any] = {}
    for k, v in metadata.items():
        if k.lower() in REDACTED_KEYS:
            clean[k] = "[REDACTED]"
        elif isinstance(v, dict):
            clean[k] = sanitize_metadata(v)
        else:
            clean[k] = v
    return clean


async def record_audit_log(
    session: AsyncSession,
    *,
    action: str,
    actor_user_id: Optional[uuid.UUID] = None,
    organization_id: Optional[uuid.UUID] = None,
    target_type: str = "",
    target_id: Optional[uuid.UUID] = None,
    metadata: Optional[Dict[str, Any]] = None,
    ip_address: Optional[str] = None,
    outcome: str = "success",
) -> AuditLog:
    entry = AuditLog(
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        metadata_json=sanitize_metadata(metadata),
        ip_address=ip_address,
        outcome=outcome,
    )
    session.add(entry)
    await session.flush()
    return entry
