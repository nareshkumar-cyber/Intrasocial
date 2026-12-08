# IntraSocial Deployment, LAN Offline Mode, Backup & Restore Guide

## 1. Environment Preparation
1. Copy `.env.example` to `.env`.
2. Generate strong secrets for `POSTGRES_PASSWORD`, `REDIS_PASSWORD`, `MINIO_ROOT_PASSWORD`, `INTERNAL_SERVICE_SECRET`, and configure Supabase keys (`SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_JWT_SECRET`).

## 2. Cloud Deployment (Supabase Cloud + Public HTTPS)
1. Apply all migrations in `supabase/migrations/0001_extensions_and_helpers.sql` through `0006_rls_policies.sql` and `supabase/seed.sql` to your Supabase project.
2. Set `STORAGE_DRIVER=supabase` and configure `SUPABASE_STORAGE_BUCKET` as a **private** bucket.
3. Point Nginx TLS certificates (`deployment/nginx/certs/server.crt` and `server.key`) to your ACME/Let's Encrypt certificates.

## 3. Internal LAN / Air-Gapped Offline Deployment
1. Generate an internal TLS certificate (or sign with your campus/enterprise internal CA):
   ```bash
   ./deployment/scripts/generate_lan_tls.sh intrasocial.local
   ```
2. Pre-download Hugging Face embedding and cross-encoder models while connected, then set `HF_HUB_OFFLINE=true` in `.env`.
3. Configure `STORAGE_DRIVER=minio` and `LLM_PROVIDER=ollama` pointing to your internal Ollama container.
4. Keep PostgreSQL (`5432`), Redis (`6379`), and MinIO (`9000`) bound only to the private Docker `internal` network—only Nginx (`80`/`443`) is exposed to the LAN.
5. Start the stack:
   ```bash
   docker compose up -d --build
   ```

## 4. Database Backup & Restore
- **Backup**: `./deployment/scripts/backup.sh ./backups`
- **Restore**: `./deployment/scripts/restore.sh ./backups/intrasocial_db_YYYYMMDD_HHMMSS.dump`
