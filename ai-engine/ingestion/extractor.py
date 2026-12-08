import hashlib
import io
import re
import unicodedata
from pypdf import PdfReader
from docx import Document as DocxDocument


def clean_and_normalize_text(text: str) -> str:
    """Normalize unicode, collapse excessive whitespace, and strip control characters."""
    normalized = unicodedata.normalize("NFKC", text)
    normalized = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", normalized)
    normalized = re.sub(r"[ \t]+", " ", normalized)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    return normalized.strip()


def extract_text_from_bytes(data: bytes, mime_type: str, filename: str = "") -> str:
    """Extract clean text from PDF, DOCX, or plain-text/markdown documents."""
    lower_name = filename.lower()
    if mime_type == "application/pdf" or lower_name.endswith(".pdf"):
        reader = PdfReader(io.BytesIO(data))
        pages = [page.extract_text() or "" for page in reader.pages]
        return clean_and_normalize_text("\n\n".join(pages))

    if (
        mime_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        or lower_name.endswith(".docx")
    ):
        doc = DocxDocument(io.BytesIO(data))
        paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
        return clean_and_normalize_text("\n\n".join(paragraphs))

    return clean_and_normalize_text(data.decode("utf-8", errors="replace"))


def compute_content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
