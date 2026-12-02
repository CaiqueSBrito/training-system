#!/bin/sh
# Backup cifrado de dados (Qdrant primeiro, Postgres depois) executado dentro do contêiner backup (DEP-BKP-001, R1, M1, B6, B7).
set -euo pipefail
set -f

umask 077

: "${PGHOST:?Defina PGHOST}"
: "${PGDATABASE:?Defina PGDATABASE}"
: "${PGUSER:?Defina PGUSER}"
: "${PGPASSWORD:?Defina PGPASSWORD}"
: "${QDRANT_URL:?Defina QDRANT_URL}"
: "${QDRANT_API_KEY:?Defina QDRANT_API_KEY}"
: "${BACKUP_AGE_RECIPIENT:?Defina BACKUP_AGE_RECIPIENT (chave pública age1...)}"
: "${BACKUP_DIR:=/backup}"
: "${IMAGE_TAG:=unknown}"
: "${BACKUP_KEEP_DAILY:=7}"
: "${BACKUP_KEEP_WEEKLY:=4}"

case "${BACKUP_AGE_RECIPIENT}" in
  age1*) ;;
  *)
    echo "ERRO: BACKUP_AGE_RECIPIENT deve ser uma chave pública age (prefixo age1)" >&2
    exit 1
    ;;
esac

TS="$(date -u +%Y%m%dT%H%M%SZ)"
TARGET_DIR="${BACKUP_DIR%/}/${TS}"
mkdir -p "${TARGET_DIR}/qdrant"
chmod 0700 "${TARGET_DIR}" "${TARGET_DIR}/qdrant"

WORK_TMP="$(mktemp -d /tmp/bkp-work-XXXXXX)"
chmod 0700 "${WORK_TMP}"

PENDING_COLLECTION_URI=""
PENDING_SNAPSHOT_URI=""

cleanup() {
  if [ -n "${PENDING_COLLECTION_URI}" ] && [ -n "${PENDING_SNAPSHOT_URI}" ]; then
    curl -fsS -H "api-key: ${QDRANT_API_KEY}" -X DELETE \
      "${QDRANT_URL%/}/collections/${PENDING_COLLECTION_URI}/snapshots/${PENDING_SNAPSHOT_URI}" >/dev/null 2>&1 || true
    PENDING_COLLECTION_URI=""
    PENDING_SNAPSHOT_URI=""
  fi
  rm -rf "${WORK_TMP}" 2>/dev/null || true
}

trap cleanup EXIT INT TERM

qdrant_curl() {
  curl -fsS -H "api-key: ${QDRANT_API_KEY}" "$@"
}

validate_collection_name() {
  col_name="$1"
  if [ -z "${col_name}" ]; then
    return 1
  fi
  case "${col_name}" in
    *..* | */* | *\\*)
      return 1
      ;;
  esac
  printf '%s' "${col_name}" | grep -Eq '^[A-Za-z0-9][A-Za-z0-9_.@-]*$'
}

# Cálculo portável do dia da semana (algoritmo de Sakamoto; 0 = domingo) para YYYYMMDD no BusyBox/Alpine (R1).
day_of_week_yyyymmdd() {
  awk -v ds="$1" 'BEGIN {
    if (length(ds) != 8 || ds !~ /^[0-9]{8}$/) { print -1; exit 0 }
    y = substr(ds, 1, 4) + 0
    m = substr(ds, 5, 2) + 0
    d = substr(ds, 7, 2) + 0
    split("0 3 2 5 0 3 5 1 4 6 2 4", t, " ")
    if (m < 3) y -= 1
    print (y + int(y/4) - int(y/100) + int(y/400) + t[m] + d) % 7
  }'
}

# 1. Qdrant primeiro (design.md §9): versão e snapshots cifrados por coleção
QDRANT_VERSION="$(qdrant_curl "${QDRANT_URL%/}/" | jq -er '.version')"
COLLECTIONS_JSON="$(qdrant_curl "${QDRANT_URL%/}/collections")"
COLLECTIONS_LIST="${WORK_TMP}/collections.list"
printf '%s' "${COLLECTIONS_JSON}" | jq -r '.result.collections[].name' > "${COLLECTIONS_LIST}"

FILES_JSON='{}'
COL_LIST_JSON='[]'

while IFS= read -r col; do
  if ! validate_collection_name "${col}"; then
    echo "ERRO: nome de coleção inválido no Qdrant: ${col}" >&2
    exit 1
  fi

  COL_URI="$(jq -rn --arg c "${col}" '$c|@uri')"
  SNAP_RESP="$(qdrant_curl -X POST "${QDRANT_URL%/}/collections/${COL_URI}/snapshots")"
  SNAP_NAME="$(printf '%s' "${SNAP_RESP}" | jq -er '.result.name')"
  SNAP_CHECKSUM="$(printf '%s' "${SNAP_RESP}" | jq -r '.result.checksum // empty')"
  SNAP_URI="$(jq -rn --arg s "${SNAP_NAME}" '$s|@uri')"

  PENDING_COLLECTION_URI="${COL_URI}"
  PENDING_SNAPSHOT_URI="${SNAP_URI}"

  TMP_RAW="${WORK_TMP}/${col}.snapshot"
  qdrant_curl -o "${TMP_RAW}" "${QDRANT_URL%/}/collections/${COL_URI}/snapshots/${SNAP_URI}"

  RAW_SHA="$(sha256sum "${TMP_RAW}" | awk '{print $1}')"
  if [ -n "${SNAP_CHECKSUM}" ] && [ "${RAW_SHA}" != "${SNAP_CHECKSUM}" ]; then
    echo "ERRO: checksum divergente no snapshot da coleção ${col}" >&2
    exit 1
  fi

  OUT_FILE="${TARGET_DIR}/qdrant/${col}.snapshot.age"
  age -r "${BACKUP_AGE_RECIPIENT}" -o "${OUT_FILE}" "${TMP_RAW}"
  rm -f "${TMP_RAW}"
  chmod 0600 "${OUT_FILE}"

  # Remove snapshot remoto do Qdrant assim que copiado e cifrado.
  qdrant_curl -X DELETE "${QDRANT_URL%/}/collections/${PENDING_COLLECTION_URI}/snapshots/${PENDING_SNAPSHOT_URI}" >/dev/null
  PENDING_COLLECTION_URI=""
  PENDING_SNAPSHOT_URI=""

  ENC_SHA="$(sha256sum "${OUT_FILE}" | awk '{print $1}')"
  REL_PATH="qdrant/${col}.snapshot.age"
  FILES_JSON="$(printf '%s' "${FILES_JSON}" | jq --arg k "${REL_PATH}" --arg v "${ENC_SHA}" '. + {($k): $v}')"
  COL_LIST_JSON="$(printf '%s' "${COL_LIST_JSON}" | jq --arg c "${col}" '. + [$c]')"
done < "${COLLECTIONS_LIST}"

# 2. Postgres depois: dump transacional único em streaming direto para cifra age (nunca em texto claro em /backup).
PG_DUMP_FILE="${TARGET_DIR}/app-postgres.dump.age"
pg_dump -Fc | age -r "${BACKUP_AGE_RECIPIENT}" -o "${PG_DUMP_FILE}"
chmod 0600 "${PG_DUMP_FILE}"
PG_SHA="$(sha256sum "${PG_DUMP_FILE}" | awk '{print $1}')"
FILES_JSON="$(printf '%s' "${FILES_JSON}" | jq --arg k "app-postgres.dump.age" --arg v "${PG_SHA}" '. + {($k): $v}')"

ALEMBIC_REV="$(psql -At -c 'SELECT version_num FROM alembic_version')"

# 3. Manifesto com SHA-256 de cada arquivo cifrado e metadados
MANIFEST_FILE="${TARGET_DIR}/manifest.json"
jq -n \
  --arg created_at_utc "${TS}" \
  --arg image_tag "${IMAGE_TAG}" \
  --arg alembic_revision "${ALEMBIC_REV}" \
  --arg qdrant_version "${QDRANT_VERSION}" \
  --arg encryption "age" \
  --argjson collections "${COL_LIST_JSON}" \
  --argjson files "${FILES_JSON}" \
  '{
    created_at_utc: $created_at_utc,
    image_tag: $image_tag,
    alembic_revision: $alembic_revision,
    qdrant_version: $qdrant_version,
    encryption: $encryption,
    collections: $collections,
    files: $files
  }' > "${MANIFEST_FILE}"
chmod 0600 "${MANIFEST_FILE}"

# 4. Retenção portável (R1): mantém os últimos BACKUP_KEEP_DAILY backups válidos e BACKUP_KEEP_WEEKLY semanais (domingos).
VALID_DIRS="$(
  find "${BACKUP_DIR%/}" -mindepth 1 -maxdepth 1 -type d | while IFS= read -r d; do
    if [ -f "${d}/manifest.json" ] && jq -e '.files | type == "object"' "${d}/manifest.json" >/dev/null 2>&1; then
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
  DOW="$(day_of_week_yyyymmdd "${DAY_PART}")"
  if [ "${DOW}" = "0" ] && [ "${WEEKLY_COUNT}" -lt "${BACKUP_KEEP_WEEKLY}" ]; then
    WEEKLY_COUNT=$((WEEKLY_COUNT + 1))
    continue
  fi
  rm -rf "${BACKUP_DIR%/}/${name}"
done

echo "backup OK: ${TARGET_DIR} (alembic=${ALEMBIC_REV}, qdrant=${QDRANT_VERSION}, encryption=age)"
