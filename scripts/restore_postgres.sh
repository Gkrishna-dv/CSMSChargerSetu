#!/usr/bin/env bash
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Usage: $0 <path-to-backup.sql.gz>"
  exit 1
fi

BACKUP_FILE="$1"
PG_CONTAINER="${PG_CONTAINER:-chargersetu-postgres-1}"
PG_USER="${POSTGRES_USER:-chargersetu}"
PG_DB="${POSTGRES_DB:-chargersetu}"

if [ -f "${BACKUP_FILE}.sha256" ]; then
  sha256sum -c "${BACKUP_FILE}.sha256"
fi

echo "Restoring '${BACKUP_FILE}' into PostgreSQL database '${PG_DB}'..."
gunzip -c "$BACKUP_FILE" | docker exec -i "$PG_CONTAINER" psql -U "$PG_USER" -d "$PG_DB"
echo "Restore complete. Run 'alembic upgrade head' to ensure schema revision is current."
