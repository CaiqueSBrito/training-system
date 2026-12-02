#!/bin/sh
# Restauração de dados (Qdrant + Postgres) executada dentro do contêiner backup (DEP-BKP-001).
set -eu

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

if [ ! -f "${MANIFEST_FILE}" ]; then
  echo "ERRO: manifest.json ausente em ${BACKUP_SRC}" >&2
  exit 1
fi

# 1. Confere SHA-256 de todos os arquivos declarados no manifesto
jq -r '.files | to_entries[] | "\(.value)  \(.key)"' "${MANIFEST_FILE}" | while IFS= read -r line; do
  EXPECTED_SHA="$(printf '%s' "${line}" | awk '{print $1}')"
  REL_PATH="$(printf '%s' "${line}" | awk '{print $2}')"
  FULL_PATH="${BACKUP_SRC}/${REL_PATH}"
  if [ ! -f "${FULL_PATH}" ]; then
    echo "ERRO: arquivo ausente no backup: ${REL_PATH}" >&2
    exit 1
  fi
  ACTUAL_SHA="$(sha256sum "${FULL_PATH}" | awk '{print $1}')"
  if [ "${ACTUAL_SHA}" != "${EXPECTED_SHA}" ]; then
    echo "ERRO: SHA-256 divergente em ${REL_PATH}" >&2
    exit 1
  fi
done

# 2. Confere compatibilidade de versão do Qdrant (mesma minor ou minor seguinte)
MANIFEST_QD_VER="$(jq -r '.qdrant_version' "${MANIFEST_FILE}")"
LIVE_QD_VER="$(curl -fsS "${QDRANT_URL%/}/" | jq -r '.version')"

M_MAJ="$(printf '%s' "${MANIFEST_QD_VER}" | cut -d. -f1)"
M_MIN="$(printf '%s' "${MANIFEST_QD_VER}" | cut -d. -f2)"
L_MAJ="$(printf '%s' "${LIVE_QD_VER}" | cut -d. -f1)"
L_MIN="$(printf '%s' "${LIVE_QD_VER}" | cut -d. -f2)"

if [ "${L_MAJ}" != "${M_MAJ}" ] || [ "${L_MIN}" -lt "${M_MIN}" ] || [ "${L_MIN}" -gt $((M_MIN + 1)) ]; then
  echo "ERRO: versão do Qdrant incompatível (backup=${MANIFEST_QD_VER}, destino=${LIVE_QD_VER})" >&2
  exit 1
fi

# 3. Restaura cada coleção do Qdrant via API oficial de upload
COLLECTIONS="$(jq -r '.collections[]' "${MANIFEST_FILE}")"
for col in ${COLLECTIONS}; do
  SNAP_FILE="${BACKUP_SRC}/qdrant/${col}.snapshot"
  curl -fsS -X POST \
    "${QDRANT_URL%/}/collections/${col}/snapshots/upload?priority=snapshot" \
    -F "snapshot=@${SNAP_FILE}" >/dev/null
done

# 4. Restaura o dump do Postgres com o papel de migração (sem dono/ACL do dump)
pg_restore \
  --no-owner \
  --no-acl \
  --exit-on-error \
  --single-transaction \
  -d "${PGDATABASE}" \
  "${BACKUP_SRC}/app-postgres.dump"

echo "restauracao OK: ${BACKUP_SRC} (qdrant=${LIVE_QD_VER})"
