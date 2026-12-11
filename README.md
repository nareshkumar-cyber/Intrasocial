# IntraSocial — Private LAN & Hotspot Social Media Platform

**IntraSocial** is a private, LAN-first, multi-tenant social networking, messaging, file-sharing, and AI knowledge platform designed for mobile hotspots, private Wi-Fi networks, colleges, and corporate LANs — without requiring public cloud servers or internet access for normal local communication and file transfers.

## Architecture Overview

```text
intrasocial/
├── frontend/          # React 18, TypeScript, Vite, Tailwind CSS, TanStack Query, Zustand, qrcode.react
│   └── Dockerfile     # Multi-stage Vite build + Nginx SPA & /api/ reverse proxy
├── backend/           # FastAPI, SQLAlchemy 2, Alembic, WebSockets, Local Auth, LAN IP Detector, Local Storage
│   └── Dockerfile     # Non-root Python 3.13 container with persistent /app/uploads
├── ai-engine/         # Python RAG, Sentence Transformers, Cross-Encoder, pgvector, Moderation
├── supabase/          # PostgreSQL + pgvector migrations (0001–0007), RLS policies, seed data
├── uploads/           # Local persistent file storage (mounted into Docker volume)
├── compose.yaml       # Full Docker Compose stack (postgres, redis, backend, ai-engine, worker, frontend)
├── .dockerignore
├── .env.example
└── docs/              # Separate component guides (Frontend, Backend, Supabase/DB, Docker, AI Engine)
```

---

## Requirements (Windows)

- **Docker Desktop for Windows** (with WSL 2 backend) and Docker Compose v2+
- Or for local non-Docker development: **Python 3.13+**, **Node.js 20+ / npm**

---

## Quick Start with Docker Compose (Windows PowerShell)

1. **Create `.env` from template and set strong local passwords:**
   ```powershell
   cd intrasocial
   Copy-Item .env.example .env
   ```
   Edit `.env` and replace `POSTGRES_PASSWORD`, `REDIS_PASSWORD`, `INTERNAL_SERVICE_SECRET`, and `LOCAL_JWT_SECRET` with strong generated secrets.

2. **Find the active Hotspot / Wi-Fi IPv4 address and subnet:**
   ```powershell
   Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } | Select-Object InterfaceAlias, IPAddress, PrefixLength
   ```
   Set `HOST_LAN_IP=<your-hotspot-ipv4>` and `HOST_LAN_SUBNET=<network/prefix>` in `.env` (for example `192.168.43.120` and `192.168.43.0/24`). Docker Desktop cannot inspect Windows adapter masks, so these settings keep QR generation and strict subnet access correct after a hotspot change.

3. **Build and start all containers:**
   ```powershell
   docker compose up --build -d
   ```

4. **Check container health and logs:**
   ```powershell
   docker compose ps
   docker compose logs -f backend
   ```

5. **Stop IntraSocial (preserving database & uploaded files):**
   ```powershell
   docker compose down
   ```
   *(Never use `docker compose down -v` unless you intend to delete persistent volumes.)*

---

## Mobile Hotspot & QR Code Joining Workflow

### Host Laptop
1. Turn on a **Mobile Hotspot** on your phone (or connect to a private Wi-Fi router).
2. Connect the host laptop to that hotspot.
3. Start IntraSocial (`docker compose up -d` or local servers).
4. Open IntraSocial in your browser (`http://localhost:3000` in Docker, or `http://localhost:5173` in local dev).
5. Register the **first account** — the first user automatically becomes the **Network Administrator**.
6. Open **Network & QR** (`/app/network`) in the sidebar to view:
   - Host LAN/Hotspot IPv4 address & reachability status
   - Automatically generated **QR Code** (never uses `localhost` or `127.0.0.1`)
   - **Download QR Code**, **Copy Invitation Link**, and **Refresh Network** buttons
   - **Connected Users & Membership Control** dashboard

### Friends / Members
1. Connect their phone or laptop to the **same mobile hotspot**.
2. Scan the QR code on the host screen (or open `http://<HOST_LAN_IP>:3000` / `:5173`).
3. Register an account. New accounts start as **Pending Member** and cannot view posts, messages, or files until approved.
4. Once the **Network Administrator** clicks **Approve** on the **Network & QR** dashboard, the member can sign in and use the full platform.

---

## Windows Firewall Configuration (PowerShell as Administrator)

Allow inbound TCP traffic on **Private** networks only (never Public) for the Frontend (`3000` Docker / `5173` Vite dev). The backend stays internal to Docker and must not have a firewall or port-forwarding rule.

```powershell
# Ensure active Wi-Fi/Hotspot profile is set to Private
Get-NetConnectionProfile | Set-NetConnectionProfile -NetworkCategory Private

# Allow only the published frontend on Private profiles
New-NetFirewallRule -DisplayName "IntraSocial Frontend (Private LAN)" -Direction Inbound -Protocol TCP -LocalPort 3000,5173 -Action Allow -Profile Private
```

---

## Changing Network / Hotspot IP

If your laptop disconnects and reconnects to a hotspot and receives a new IPv4 address:
- **Local non-Docker server:** Click **Refresh Network** on the **Network & QR** page (`/app/network`). IntraSocial detects the new IPv4 interface and regenerates the QR code automatically.
- **Docker Compose:** Update `HOST_LAN_IP` and `HOST_LAN_SUBNET` in `.env`, then run `docker compose up -d`. The current QR and strict subnet policy use the updated values.

---

## Security & Private Access Control

- **Subnet Allowlisting (`LAN_ONLY_ACCESS=true`, `STRICT_HOTSPOT_SUBNET=true`):** Backend `PrivateNetworkAccessMiddleware` rejects public and off-subnet peers (`403 Forbidden`) and only trusts `X-Forwarded-For` from the fixed Docker frontend subnet.
- **RBAC & Membership Approval:** Roles include `network_admin`, `approved_member`, `pending_member`, and `blocked_member`. Blocked/removed users have their sessions revoked immediately.
- **Local File Storage:** Files are stored in the persistent `uploads_data` Docker volume (`/app/uploads`) with filename sanitization, size/MIME limits, and short-lived HMAC-signed download tokens.

---

## Backup & Restore (Windows PowerShell)

### Backup PostgreSQL & Uploads
```powershell
$ts = Get-Date -Format "yyyyMMdd-HHmmss"
docker compose exec -T postgres pg_dump -U postgres intrasocial > "backup-db-$ts.sql"
docker run --rm -v intrasocial_uploads_data:/data -v "${PWD}:/backup" alpine tar czf "/backup/backup-uploads-$ts.tar.gz" -C /data .
```

### Restore PostgreSQL & Uploads
```powershell
Get-Content "backup-db-<timestamp>.sql" | docker compose exec -T postgres psql -U postgres -d intrasocial
docker run --rm -v intrasocial_uploads_data:/data -v "${PWD}:/backup" alpine tar xzf "/backup/backup-uploads-<timestamp>.tar.gz" -C /data
```

---

## Troubleshooting Connection Problems

- **Phone cannot load the QR URL:**
  1. Confirm both laptop and phone are on the **same hotspot/Wi-Fi**.
  2. Disable **AP Isolation / Client Isolation** in hotspot/router settings if enabled.
  3. Verify Windows Firewall rules above are applied and the network profile is **Private**, not **Public**.
  4. Click **Refresh Network** on `/app/network` to verify the latest IPv4 address.

---

## Component Guides

- [Frontend Guide (React, TypeScript, Vite, Tailwind)](file:///C:/Users/nareshkuar/OneDrive/Documents/New%20folder/intrasocial/docs/FRONTEND.md)
- [Backend Guide (FastAPI, SQLAlchemy, WebSockets, Celery)](file:///C:/Users/nareshkuar/OneDrive/Documents/New%20folder/intrasocial/docs/BACKEND.md)
- [Supabase & Database Guide (PostgreSQL, pgvector, Migrations, RLS)](file:///C:/Users/nareshkuar/OneDrive/Documents/New%20folder/intrasocial/docs/SUPABASE_AND_DATABASE.md)
- [Docker & Deployment Guide (Compose, Nginx, LAN/Offline, Backups)](file:///C:/Users/nareshkuar/OneDrive/Documents/New%20folder/intrasocial/docs/DOCKER_AND_DEPLOYMENT.md)
- [AI Engine Guide (RAG Pipeline, Embeddings, Reranking, Moderation)](file:///C:/Users/nareshkuar/OneDrive/Documents/New%20folder/intrasocial/docs/AI_ENGINE.md)
