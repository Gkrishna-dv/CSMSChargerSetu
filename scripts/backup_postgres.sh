#!/usr/bin/env bash
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-./backups}"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
PG_CONTAINER="${PG_CONTAINER:-chargersetu-postgres-1}"
PG_USER="${POSTGRES_USER:-chargersetu}"
PG_DB="${POSTGRES_DB:-chargersetu}"

mkdir -p "$BACKUP_DIR"
OUT_FILE="${BACKUP_DIR}/chargersetu_${TIMESTAMP}.sql.gz"

echo "Backing up PostgreSQL database '${PG_DB}' to ${OUT_FILE}..."
docker exec -t "$PG_CONTAINER" pg_dump -U "$PG_USER" -d "$PG_DB" --no-owner --clean --if-exists | gzip > "$OUT_FILE"
sha256sum "$OUT_FILE" > "${OUT_FILE}.sha256"
echo "Backup complete: ${OUT_FILE}"
