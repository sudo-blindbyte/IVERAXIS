#!/usr/bin/env bash
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-./backups}"
mkdir -p "$BACKUP_DIR"
STAMP="$(date -u +%Y%m%d_%H%M%S)"
OUT="$BACKUP_DIR/iveraxis_${STAMP}.dump"

if [ -n "${DATABASE_URL:-}" ]; then
  pg_dump "$DATABASE_URL" --format=custom --no-owner --file="$OUT"
else
  docker compose exec -T postgres pg_dump -U iveraxis -d iveraxis --format=custom --no-owner > "$OUT"
fi

echo "Backup written to $OUT ($(wc -c < "$OUT") bytes)"
find "$BACKUP_DIR" -name "iveraxis_*.dump" -mtime +14 -delete
