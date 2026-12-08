import hashlib
import re
from typing import Any, Dict, List

URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
IP_URL_RE = re.compile(r"https?://\d{1,3}(?:\.\d{1,3}){3}", re.IGNORECASE)
SHORTENER_DOMAINS = {"bit.ly", "tinyurl.com", "t.co", "goo.gl", "rb.gy", "cutt.ly"}
PHISHING_KEYWORDS = {"verify your password", "urgent wire transfer", "login immediately", "suspended account", "seed phrase", "gift card code"}
ABUSIVE_TERMS = {"kill yourself", "hate crime", "racial slur", "doxx"}
SPAM_PATTERNS = [
    re.compile(r"(buy now|earn \$\d{4,}|crypto giveaway|click here fast)", re.IGNORECASE),
    re.compile(r"(.)\1{10,}"),  # excessive character repetition
]


def moderate_content(text: str, recent_hashes: List[str] | None = None) -> Dict[str, Any]:
    """Analyze text for spam, abuse, suspicious/phishing URLs, and duplicate content."""
    lower = text.lower()
    categories: Dict[str, float] = {
        "spam": 0.0,
        "abuse": 0.0,
        "phishing_url": 0.0,
        "duplicate": 0.0,
    }
    reasons: List[str] = []

    urls = URL_RE.findall(text)
    for url in urls:
        if IP_URL_RE.match(url):
            categories["phishing_url"] = max(categories["phishing_url"], 0.92)
            reasons.append("Direct IP-address URL detected.")
        domain = url.split("//", 1)[-1].split("/", 1)[0].lower()
        if domain in SHORTENER_DOMAINS:
            categories["phishing_url"] = max(categories["phishing_url"], 0.65)
            reasons.append(f"Suspicious URL shortener detected ({domain}).")

    for kw in PHISHING_KEYWORDS:
        if kw in lower:
            categories["phishing_url"] = max(categories["phishing_url"], 0.85)
            reasons.append(f"Phishing phrase matched: '{kw}'.")

    for term in ABUSIVE_TERMS:
        if term in lower:
            categories["abuse"] = max(categories["abuse"], 0.95)
            reasons.append("Abusive or threatening language detected.")

    for pat in SPAM_PATTERNS:
        if pat.search(text):
            categories["spam"] = max(categories["spam"], 0.8)
            reasons.append("Spam pattern detected.")

    content_hash = hashlib.sha256(re.sub(r"\s+", " ", lower.strip()).encode("utf-8")).hexdigest()
    if recent_hashes and content_hash in recent_hashes:
        categories["duplicate"] = 1.0
        reasons.append("Duplicate content detected.")

    max_score = max(categories.values())
    flagged = max_score >= 0.65
    return {
        "flagged": flagged,
        "confidence_score": round(max_score, 3),
        "categories": categories,
        "rationale": "; ".join(reasons) if reasons else "No policy violations detected.",
        "content_hash": content_hash,
    }
