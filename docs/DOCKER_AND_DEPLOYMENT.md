# IntraSocial Docker & Deployment Guide

IntraSocial supports **Cloud**, **Internal LAN**, and **Self-Hosted Docker** deployments.

## Docker Services (`docker-compose.yml`)

| Service | Image / Build | Purpose |
| :--- | :--- | :--- |
| `postgres` | `pgvector/pgvector:pg16` | Primary PostgreSQL database with `pgvector` and auto-loaded `supabase/migrations/` |
| `redis` | `redis:7.4-alpine` | Password-protected Redis for WebSocket Pub/Sub, presence, rate limiting, Celery broker |
| `minio` | `minio/minio:latest` | Self-hosted S3-compatible private object storage |
| `ai-engine` | `deployment/docker/ai-engine.Dockerfile` | Python AI/RAG & moderation microservice (`8001`) |
| `backend` | `deployment/docker/backend.Dockerfile` | FastAPI REST & WebSocket API (`8000`) |
| `worker` | `deployment/docker/backend.Dockerfile` | Celery async background worker |
| `frontend` | `deployment/docker/frontend.Dockerfile` | Multi-stage Vite build served by Nginx |
| `nginx` | `nginx:1.27-alpine` | TLS termination, HTTP->HTTPS redirect, `/api/` & WebSocket proxy (`80`, `443`) |

All services communicate over the private `internal` Docker network; only `nginx` exposes ports `80` and `443`.

## Quick Docker Start

1. Copy `.env.example` to `.env` and set strong values for `POSTGRES_PASSWORD`, `REDIS_PASSWORD`, `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD`, `INTERNAL_SERVICE_SECRET`, and Supabase/LLM variables.
2. Generate LAN TLS certificates (or place your CA-signed certs in `deployment/nginx/certs/`):
   ```bash
   ./deployment/scripts/generate_lan_tls.sh intrasocial.local
   ```
3. Build and start:
   ```bash
   docker compose up -d --build
   ```

## Backup & Restore Scripts

- **Backup**: `./deployment/scripts/backup.sh ./backups`
- **Restore**: `./deployment/scripts/restore.sh ./backups/intrasocial_db_YYYYMMDD_HHMMSS.dump`

See [DEPLOYMENT_AND_BACKUP.md](file:///C:/Users/nareshkuar/OneDrive/Documents/New%20folder/intrasocial/docs/DEPLOYMENT_AND_BACKUP.md) for offline/air-gapped Hugging Face model caching details.
