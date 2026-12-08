# IntraSocial AI Engine Guide

`ai-engine/` is a standalone Python microservice handling document ingestion, chunking, embeddings, pgvector retrieval, cross-encoder reranking, RAG generation, content assistance, and moderation.

## Directory Structure

```text
ai-engine/
├── app.py                   # FastAPI service (/health, /ingest/text, /rag/query, /moderate, /assist)
├── config.py                # AISettings (embedding/reranker models, HF_HUB_OFFLINE, LLM_PROVIDER)
├── ingestion/extractor.py   # PDF (pypdf), DOCX (python-docx), text cleaning & SHA-256 hashing
├── chunking/chunker.py      # Overlapping word-window chunking with metadata
├── embeddings/embedder.py   # Sentence Transformers (all-MiniLM-L6-v2) with deterministic fallback
├── retrieval/retriever.py   # pgvector cosine similarity with mandatory tenant & ACL SQL pre-filtering
├── reranking/reranker.py    # Cross-Encoder (ms-marco-MiniLM-L-6-v2) with lexical overlap fallback
├── generation/generator.py  # Citation-grounded RAG synthesis & content assistant (Ollama / OpenAI-compatible)
├── moderation/classifier.py # Spam, abuse, phishing/IP-URL, and duplicate detection
└── security/guard.py        # sanitize_retrieved_chunk_text() & verify_chunk_acl()
```

## RAG Security Controls

1. **Pre-Retrieval Filtering**: `retrieve_accessible_chunks_pg` filters by `organization_id`, `is_active = true`, and user access (`owner_id`, `organization`, `department_id`, `community_id`) inside SQL before returning chunks.
2. **Post-Retrieval Re-Verification**: `verify_chunk_acl` re-checks every chunk before it reaches generation.
3. **Prompt-Injection Defense**: `sanitize_retrieved_chunk_text` neutralizes instruction-override phrases and wraps retrieved chunks in `<document_context>` delimiters.
4. **Honest Unconfigured State**: When `LLM_PROVIDER=unconfigured`, `/rag/query` and `/assist` explicitly report `llm_status: "unconfigured"` rather than fabricating generative output.

## Commands

```bash
cd intrasocial/ai-engine
..\backend\.venv\Scripts\python.exe -m uvicorn app:app --reload --port 8001
```

Run AI Engine tests from `intrasocial/`:
```bash
backend\.venv\Scripts\python.exe -m pytest tests/ai -v
```
