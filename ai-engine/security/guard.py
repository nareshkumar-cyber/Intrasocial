import re
from typing import Any, Dict, List, Optional

INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(the\s+)?system\s+prompt", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+(in\s+)?developer\s+mode", re.IGNORECASE),
    re.compile(r"<\|im_start\|>|<\|im_end\|>|\[INST\]|\[/INST\]", re.IGNORECASE),
]


def sanitize_retrieved_chunk_text(text: str) -> str:
    """Neutralize prompt-injection directives inside untrusted uploaded documents."""
    sanitized = text
    for pattern in INJECTION_PATTERNS:
        sanitized = pattern.sub("[REDACTED_DIRECTIVE]", sanitized)
    return sanitized


def verify_chunk_acl(
    chunk: Dict[str, Any],
    *,
    organization_id: str,
    user_id: str,
    department_id: Optional[str],
    community_ids: List[str],
) -> bool:
    """Mandatory post-retrieval ACL re-verification before LLM generation."""
    if str(chunk.get("organization_id")) != str(organization_id):
        return False
    if not chunk.get("is_active", True):
        return False

    visibility = chunk.get("visibility", "private")
    if str(chunk.get("owner_id")) == str(user_id):
        return True
    if visibility == "organization":
        return True
    if visibility == "department":
        return bool(department_id and str(chunk.get("department_id")) == str(department_id))
    if visibility == "community":
        return bool(chunk.get("community_id") and str(chunk.get("community_id")) in {str(c) for c in community_ids})
    return False
