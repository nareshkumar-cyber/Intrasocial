#!/usr/bin/env bash
set -euo pipefail

BACKUP_DIR="${1:-./backups}"
TIMESTAMP="$(date -u +%Y%m%d_%H%M%S)"
mkdir -p "$BACKUP_DIR"

echo "Creating PostgreSQL custom-format backup..."
docker compose exec -T postgres pg_dump -U "${POSTGRES_USER:-postgres}" -d "${POSTGRES_DB:-intrasocial}" -Fc > "$BACKUP_DIR/intrasocial_db_${TIMESTAMP}.dump"
echo "Backup saved to $BACKUP_DIR/intrasocial_db_${TIMESTAMP}.dump"
