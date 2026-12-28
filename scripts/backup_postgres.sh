#!/usr/bin/env bash
set -euo pipefail

export PATH="/Applications/Docker.app/Contents/Resources/bin:$HOME/.docker/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$PATH"

BACKUP_DIR="${AGENTCAST_BACKUP_DIR:-$HOME/Backups/agentcast-studio}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-14}"
PG_CONTAINER="${AGENTCAST_PG_CONTAINER:-newsroom_newsroom_pg}"
TS="$(date +%Y%m%d_%H%M%S)"
TMP_FILE="$BACKUP_DIR/.tmp_agentcast_pg_${TS}.sql.gz"
OUT_FILE="$BACKUP_DIR/agentcast_pg_${TS}.sql.gz"

mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"

DOCKER_BIN="$(command -v docker || true)"
if [ -n "$DOCKER_BIN" ] && "$DOCKER_BIN" ps --format '{{.Names}}' 2>/dev/null | grep -qx "$PG_CONTAINER"; then
  "$DOCKER_BIN" exec "$PG_CONTAINER" sh -c 'pg_dump -U "${POSTGRES_USER:-newsroom}" -d "${POSTGRES_DB:-newsroom_control_plane}" --clean --if-exists --no-owner --no-privileges' | gzip -9 > "$TMP_FILE"
elif [ -n "${DATABASE_URL:-}" ] && command -v pg_dump >/dev/null 2>&1; then
  pg_dump "$DATABASE_URL" --clean --if-exists --no-owner --no-privileges | gzip -9 > "$TMP_FILE"
else
  echo "[$(date -Iseconds)] SKIP: Postgres container '$PG_CONTAINER' is not running (standby mode) and DATABASE_URL/pg_dump unavailable."
  exit 0
fi

# Verify archive integrity and non-trivial size
gzip -t "$TMP_FILE"
SIZE_BYTES="$(wc -c < "$TMP_FILE" | tr -d ' ')"
if [ "$SIZE_BYTES" -lt 512 ]; then
  rm -f "$TMP_FILE"
  echo "[$(date -Iseconds)] ERROR: Backup file unexpectedly small (${SIZE_BYTES} bytes)." >&2
  exit 1
fi

mv "$TMP_FILE" "$OUT_FILE"
chmod 600 "$OUT_FILE"

# Retention cleanup (keep last RETENTION_DAYS days)
find "$BACKUP_DIR" -maxdepth 1 -type f -name 'agentcast_pg_*.sql.gz' -mtime "+$RETENTION_DAYS" -delete 2>/dev/null || true

COUNT="$(find "$BACKUP_DIR" -maxdepth 1 -type f -name 'agentcast_pg_*.sql.gz' | wc -l | tr -d ' ')"
echo "[$(date -Iseconds)] OK: Backup saved -> $OUT_FILE (${SIZE_BYTES} bytes | total retained: ${COUNT})"
