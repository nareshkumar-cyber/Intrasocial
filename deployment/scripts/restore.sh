#!/usr/bin/env bash
set -euo pipefail

DUMP_FILE="${1:?Usage: restore.sh <path-to-dump-file>}"
if [ ! -f "$DUMP_FILE" ]; then
    echo "Dump file not found: $DUMP_FILE" >&2
    exit 1
fi

echo "Restoring PostgreSQL backup from $DUMP_FILE..."
cat "$DUMP_FILE" | docker compose exec -T postgres pg_restore -U "${POSTGRES_USER:-postgres}" -d "${POSTGRES_DB:-intrasocial}" --clean --if-exists --no-owner
echo "Restore complete."
