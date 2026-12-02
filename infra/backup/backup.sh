#!/bin/sh
# Backup de dados (Qdrant primeiro, Postgres depois) executado dentro do contêiner backup (DEP-BKP-001).
set -eu

umask 077

: "${PGHOST:?Defina PGHOST}"
: "${PGDATABASE:?Defina PGDATABASE}"
: "${PGUSER:?Defina PGUSER}"
: "${PGPASSWORD:?Defina PGPASSWORD}"
: "${QDRANT_URL:?Defina QDRANT_URL}"
: "${BACKUP_DIR:=/backup}"
: "${IMAGE_TAG:=unknown}"
: "${BACKUP_KEEP_DAILY:=7}"
: "${BACKUP_KEEP_WEEKLY:=4}"

TS="$(date -u +%Y%m%dT%H%M%SZ)"
TARGET_DIR="${BACKUP_DIR%/}/${TS}"
mkdir -p "${TARGET_DIR}/qdrant"
chmod 0700 "${TARGET_DIR}" "${TARGET_DIR}/qdrant"

PENDING_COLLECTION=""
PENDING_SNAPSHOT=""

cleanup_remote_snapshot() {
  if [ -n "${PENDING_COLLECTION}" ] && [ -n "${PENDING_SNAPSHOT}" ]; then
    curl -fsS -X DELETE "${QDRANT_URL%/}/collections/${PENDING_COLLECTION}/snapshots/${PENDING_SNAPSHOT}" >/dev/null 2>&1 || true
    PENDING_COLLECTION=""
    PENDING_SNAPSHOT=""
  fi
}

trap cleanup_remote_snapshot EXIT INT TERM

# 1. Qdrant primeiro (design.md §9): versão e snapshots por coleção
QDRANT_VERSION="$(curl -fsS "${QDRANT_URL%/}/" | jq -r '.version')"
COLLECTIONS_JSON="$(curl -fsS "${QDRANT_URL%/}/collections")"
COLLECTIONS="$(printf '%s' "${COLLECTIONS_JSON}" | jq -r '.result.collections[].name')"

FILES_JSON='{}'
COL_LIST_JSON='[]'

for col in ${COLLECTIONS}; do
  SNAP_RESP="$(curl -fsS -X POST "${QDRANT_URL%/}/collections/${col}/snapshots")"
  SNAP_NAME="$(printf '%s' "${SNAP_RESP}" | jq -r '.result.name')"
  SNAP_CHECKSUM="$(printf '%s' "${SNAP_RESP}" | jq -r '.result.checksum // empty')"

  PENDING_COLLECTION="${col}"
  PENDING_SNAPSHOT="${SNAP_NAME}"

  OUT_FILE="${TARGET_DIR}/qdrant/${col}.snapshot"
  curl -fsS -o "${OUT_FILE}" "${QDRANT_URL%/}/collections/${col}/snapshots/${SNAP_NAME}"
  chmod 0600 "${OUT_FILE}"

  LOCAL_SHA="$(sha256sum "${OUT_FILE}" | awk '{print $1}')"
  if [ -n "${SNAP_CHECKSUM}" ] && [ "${LOCAL_SHA}" != "${SNAP_CHECKSUM}" ]; then
    echo "ERRO: checksum divergente no snapshot da coleção ${col}" >&2
    exit 1
  fi

  cleanup_remote_snapshot

  REL_PATH="qdrant/${col}.snapshot"
  FILES_JSON="$(printf '%s' "${FILES_JSON}" | jq --arg k "${REL_PATH}" --arg v "${LOCAL_SHA}" '. + {($k): $v}')"
  COL_LIST_JSON="$(printf '%s' "${COL_LIST_JSON}" | jq --arg c "${col}" '. + [$c]')"
done

# 2. Postgres depois: dump transacional único com papel de migração
PG_DUMP_FILE="${TARGET_DIR}/app-postgres.dump"
pg_dump -Fc -f "${PG_DUMP_FILE}"
chmod 0600 "${PG_DUMP_FILE}"
PG_SHA="$(sha256sum "${PG_DUMP_FILE}" | awk '{print $1}')"
FILES_JSON="$(printf '%s' "${FILES_JSON}" | jq --arg k "app-postgres.dump" --arg v "${PG_SHA}" '. + {($k): $v}')"

ALEMBIC_REV="$(psql -At -c 'SELECT version_num FROM alembic_version')"

# 3. Manifesto com SHA-256 de cada arquivo e metadados
MANIFEST_FILE="${TARGET_DIR}/manifest.json"
jq -n \
  --arg created_at_utc "${TS}" \
  --arg image_tag "${IMAGE_TAG}" \
  --arg alembic_revision "${ALEMBIC_REV}" \
  --arg qdrant_version "${QDRANT_VERSION}" \
  --argjson collections "${COL_LIST_JSON}" \
  --argjson files "${FILES_JSON}" \
  '{
    created_at_utc: $created_at_utc,
    image_tag: $image_tag,
    alembic_revision: $alembic_revision,
    qdrant_version: $qdrant_version,
    collections: $collections,
    files: $files
  }' > "${MANIFEST_FILE}"
chmod 0600 "${MANIFEST_FILE}"

# 4. Retenção: mantém os últimos BACKUP_KEEP_DAILY backups válidos e BACKUP_KEEP_WEEKLY semanais (domingos)
VALID_DIRS="$(
  for d in "${BACKUP_DIR%/}"/*; do
    if [ -d "${d}" ] && [ -f "${d}/manifest.json" ] && jq -e '.files' "${d}/manifest.json" >/dev/null 2>&1; then
      basename "${d}"
    fi
  done | sort -r
)"

KEEP_COUNT=0
WEEKLY_COUNT=0
for name in ${VALID_DIRS}; do
  KEEP_COUNT=$((KEEP_COUNT + 1))
  if [ "${KEEP_COUNT}" -le "${BACKUP_KEEP_DAILY}" ]; then
    continue
  fi
  DAY_PART="$(printf '%s' "${name}" | cut -c1-8)"
  DOW="$(date -u -d "${DAY_PART}" +%u 2>/dev/null || echo 0)"
  if [ "${DOW}" = "7" ] && [ "${WEEKLY_COUNT}" -lt "${BACKUP_KEEP_WEEKLY}" ]; then
    WEEKLY_COUNT=$((WEEKLY_COUNT + 1))
    continue
  fi
  rm -rf "${BACKUP_DIR%/}/${name}"
done

echo "backup OK: ${TARGET_DIR} (alembic=${ALEMBIC_REV}, qdrant=${QDRANT_VERSION})"
