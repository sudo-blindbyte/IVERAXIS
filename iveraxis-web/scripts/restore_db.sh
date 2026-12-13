#!/usr/bin/env bash
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Usage: $0 <backup.dump>"
  exit 1
fi

DUMP="$1"
if [ -n "${DATABASE_URL:-}" ]; then
  pg_restore --clean --if-exists --no-owner --dbname="$DATABASE_URL" "$DUMP"
else
  docker compose exec -T postgres pg_restore -U iveraxis -d iveraxis --clean --if-exists --no-owner < "$DUMP"
fi

echo "Restore completed from $DUMP"
