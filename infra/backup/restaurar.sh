#!/bin/sh
# Restauração de dados cifrados com age (Qdrant + Postgres) executada dentro do contêiner backup (DEP-BKP-001, M1, B6, B7).
set -euo pipefail
set -f

umask 077

if [ "$#" -ne 1 ]; then
  echo "Uso: restaurar.sh <diretorio_do_backup>" >&2
  exit 2
fi

BACKUP_SRC="${1%/}"
MANIFEST_FILE="${BACKUP_SRC}/manifest.json"

: "${PGHOST:?Defina PGHOST}"
: "${PGDATABASE:?Defina PGDATABASE}"
: "${PGUSER:?Defina PGUSER}"
: "${PGPASSWORD:?Defina PGPASSWORD}"
: "${QDRANT_URL:?Defina QDRANT_URL}"
: "${QDRANT_API_KEY:?Defina QDRANT_API_KEY}"

if [ ! -f "${MANIFEST_FILE}" ]; then
  echo "ERRO: manifest.json ausente em ${BACKUP_SRC}" >&2
  exit 1
fi

WORK_TMP="$(mktemp -d /tmp/restore-work-XXXXXX)"
chmod 0700 "${WORK_TMP}"
cleanup() {
  rm -rf "${WORK_TMP}" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

# Chave privada age entra somente na restauração (arquivo montado :ro ou variável em ambiente efêmero).
IDENTITY_FILE=""
if [ -n "${BACKUP_AGE_IDENTITY_FILE:-}" ] && [ -f "${BACKUP_AGE_IDENTITY_FILE}" ]; then
  IDENTITY_FILE="${BACKUP_AGE_IDENTITY_FILE}"
elif [ -n "${BACKUP_AGE_IDENTITY:-}" ]; then
  IDENTITY_FILE="${WORK_TMP}/age.key"
  printf '%s\n' "${BACKUP_AGE_IDENTITY}" > "${IDENTITY_FILE}"
  chmod 0600 "${IDENTITY_FILE}"
else
  echo "ERRO: defina BACKUP_AGE_IDENTITY_FILE (montado :ro) ou BACKUP_AGE_IDENTITY para decifrar o backup" >&2
  exit 1
fi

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

# Valida estrutura do manifesto (M1): .files precisa ser objeto não vazio e .collections precisa ser array.
jq -e '(.files | type == "object") and (.files | length > 0) and (.collections | type == "array")' "${MANIFEST_FILE}" >/dev/null

verify_manifest_file() {
  REL_KEY="$1"
  EXPECTED_SHA="$(jq -er --arg k "${REL_KEY}" '.files[$k]' "${MANIFEST_FILE}")"
  if ! printf '%s' "${EXPECTED_SHA}" | grep -Eq '^[0-9a-f]{64}$'; then
    echo "ERRO: SHA-256 inválido no manifesto para ${REL_KEY}" >&2
    exit 1
  fi
  FULL_PATH="${BACKUP_SRC}/${REL_KEY}"
  if [ ! -f "${FULL_PATH}" ]; then
    echo "ERRO: arquivo ausente no backup: ${REL_KEY}" >&2
    exit 1
  fi
  ACTUAL_SHA="$(sha256sum "${FULL_PATH}" | awk '{print $1}')"
  if [ "${ACTUAL_SHA}" != "${EXPECTED_SHA}" ]; then
    echo "ERRO: SHA-256 divergente em ${REL_KEY}" >&2
    exit 1
  fi
}

# 1. Confere hash explícito do dump Postgres e de cada coleção declarada em .collections (M1)
verify_manifest_file "app-postgres.dump.age"

COLLECTIONS_LIST="${WORK_TMP}/collections.list"
jq -r '.collections[]' "${MANIFEST_FILE}" > "${COLLECTIONS_LIST}"
while IFS= read -r col; do
  if ! validate_collection_name "${col}"; then
    echo "ERRO: nome de coleção inválido no manifesto: ${col}" >&2
    exit 1
  fi
  verify_manifest_file "qdrant/${col}.snapshot.age"
done < "${COLLECTIONS_LIST}"

# 2. Confere compatibilidade de versão do Qdrant (mesma minor ou minor seguinte)
MANIFEST_QD_VER="$(jq -er '.qdrant_version' "${MANIFEST_FILE}")"
LIVE_QD_VER="$(qdrant_curl "${QDRANT_URL%/}/" | jq -er '.version')"

M_MAJ="$(printf '%s' "${MANIFEST_QD_VER}" | cut -d. -f1)"
M_MIN="$(printf '%s' "${MANIFEST_QD_VER}" | cut -d. -f2)"
L_MAJ="$(printf '%s' "${LIVE_QD_VER}" | cut -d. -f1)"
L_MIN="$(printf '%s' "${LIVE_QD_VER}" | cut -d. -f2)"

if [ "${L_MAJ}" != "${M_MAJ}" ] || [ "${L_MIN}" -lt "${M_MIN}" ] || [ "${L_MIN}" -gt $((M_MIN + 1)) ]; then
  echo "ERRO: versão do Qdrant incompatível (backup=${MANIFEST_QD_VER}, destino=${LIVE_QD_VER})" >&2
  exit 1
fi

# 3. Decifra e restaura cada coleção do Qdrant via API oficial de upload
while IFS= read -r col; do
  COL_URI="$(jq -rn --arg c "${col}" '$c|@uri')"
  SNAP_ENC="${BACKUP_SRC}/qdrant/${col}.snapshot.age"
  SNAP_DEC="${WORK_TMP}/${col}.snapshot"
  age -d -i "${IDENTITY_FILE}" -o "${SNAP_DEC}" "${SNAP_ENC}"
  chmod 0600 "${SNAP_DEC}"
  qdrant_curl -X POST \
    "${QDRANT_URL%/}/collections/${COL_URI}/snapshots/upload?priority=snapshot" \
    -F "snapshot=@${SNAP_DEC}" >/dev/null
  rm -f "${SNAP_DEC}"
done < "${COLLECTIONS_LIST}"

# 4. Decifra em streaming e restaura o dump do Postgres com o papel de migração (sem dono/ACL do dump)
age -d -i "${IDENTITY_FILE}" "${BACKUP_SRC}/app-postgres.dump.age" | \
  pg_restore \
    --no-owner \
    --no-acl \
    --exit-on-error \
    --single-transaction \
    -d "${PGDATABASE}"

echo "restauracao OK: ${BACKUP_SRC} (qdrant=${LIVE_QD_VER})"
