#!/bin/sh
# Orquestração no host da restauração em pilha nova ou volumes limpos (design.md §9, R3, B7, B8, B9, M1).
set -eu
set -f

if [ "$#" -ne 1 ]; then
  echo "Uso: restaurar-host.sh <nome_ou_caminho_do_diretorio_de_backup>" >&2
  exit 2
fi

BACKUP_NAME="$(basename "$1")"
COMPOSE_FILE="${COMPOSE_FILE:-infra/compose.prod.yaml}"
ENV_FILE="${ENV_FILE:-/etc/training-system/.env.production}"
BACKUP_HOST_DIR="${BACKUP_HOST_DIR:-/var/backups/training-system}"
PROJECT_ARGS=""
if [ -n "${COMPOSE_PROJECT_NAME:-}" ]; then
  PROJECT_ARGS="-p ${COMPOSE_PROJECT_NAME}"
fi

: "${BACKUP_AGE_IDENTITY_FILE:?Defina BACKUP_AGE_IDENTITY_FILE (caminho no host da chave privada age)}"
if [ ! -f "${BACKUP_AGE_IDENTITY_FILE}" ]; then
  echo "ERRO: arquivo de chave privada age não encontrado: ${BACKUP_AGE_IDENTITY_FILE}" >&2
  exit 1
fi

MANIFEST_HOST="${BACKUP_HOST_DIR%/}/${BACKUP_NAME}/manifest.json"
if [ ! -f "${MANIFEST_HOST}" ]; then
  echo "ERRO: manifest.json não encontrado em ${MANIFEST_HOST}" >&2
  exit 1
fi

compose() {
  # shellcheck disable=SC2086
  docker compose ${PROJECT_ARGS} -f "${COMPOSE_FILE}" --env-file "${ENV_FILE}" "$@"
}

# B9: valida IMAGE_TAG do manifesto antes de derrubar a pilha (SHA-1 de 40 hex, ou tag local documentada se autorizada).
RESTORE_TAG="$(sed -n 's/.*"image_tag":[[:space:]]*"\([^"]*\)".*/\1/p' "${MANIFEST_HOST}" | head -n1)"
if ! printf '%s' "${RESTORE_TAG}" | grep -Eq '^[0-9a-f]{40}$'; then
  if [ "${ALLOW_LOCAL_TEST_IMAGE_TAG:-0}" = "1" ] && [ "${RESTORE_TAG}" = "t033-local-test" ]; then
    :
  else
    echo "ERRO: image_tag inválido no manifesto (${RESTORE_TAG}); esperado SHA completo de 40 caracteres hexadecimais" >&2
    exit 1
  fi
fi

if [ "${CONFIRM_WIPE_VOLUMES:-}" != "SIM" ]; then
  echo "ATENÇÃO: esta operação derruba a pilha atual e remove somente os volumes de dados (app_postgres_data, qdrant_data e qdrant_snapshots)." >&2
  echo "Volumes do Caddy (caddy_data, caddy_config) e do Langfuse são preservados." >&2
  echo "Defina CONFIRM_WIPE_VOLUMES=SIM para prosseguir." >&2
  exit 2
fi

# Descobre o nome efetivo do projeto Compose para remover apenas os 3 volumes autorizados (R3/B8).
if [ -n "${COMPOSE_PROJECT_NAME:-}" ]; then
  EFFECTIVE_PROJECT="${COMPOSE_PROJECT_NAME}"
else
  EFFECTIVE_PROJECT="$(compose config --format json | sed -n 's/^[[:space:]]*"name":[[:space:]]*"\([^"]*\)".*/\1/p' | head -n1)"
fi
if [ -z "${EFFECTIVE_PROJECT}" ]; then
  echo "ERRO: não foi possível determinar o nome do projeto Compose" >&2
  exit 1
fi

# R3/B8/N-B2: NUNCA usar `down -v`; derruba contêineres/redes, remove apenas os 3 volumes de dados e falha fechado se algum persistir.
compose down --remove-orphans
for vol in app_postgres_data qdrant_data qdrant_snapshots; do
  vol_name="${EFFECTIVE_PROJECT}_${vol}"
  if docker volume inspect "${vol_name}" >/dev/null 2>&1; then
    docker volume rm -f "${vol_name}" >/dev/null
  fi
  if docker volume inspect "${vol_name}" >/dev/null 2>&1; then
    echo "ERRO: volume ${vol_name} ainda existe após tentativa de remoção" >&2
    exit 1
  fi
done

# B7/N-B1: lê credenciais do papel de migração do ENV_FILE e passa PGPASSWORD só via ambiente exportado (nunca em argv).
MIG_USER="$(sed -n 's/^APP_POSTGRES_MIGRATOR_USER=//p' "${ENV_FILE}" | head -n1)"
MIG_PASS="$(sed -n 's/^APP_POSTGRES_MIGRATOR_PASSWORD=//p' "${ENV_FILE}" | head -n1)"
if [ -z "${MIG_USER}" ] || [ -z "${MIG_PASS}" ]; then
  echo "ERRO: APP_POSTGRES_MIGRATOR_USER/PASSWORD ausentes em ${ENV_FILE}" >&2
  exit 1
fi

compose up -d --wait app-postgres qdrant
export PGPASSWORD="${MIG_PASS}"
trap 'unset PGPASSWORD' EXIT INT TERM
compose --profile ops run --rm \
  -e "PGUSER=${MIG_USER}" \
  -e PGPASSWORD \
  -e "BACKUP_AGE_IDENTITY_FILE=/run/secrets/backup-age.key" \
  -v "${BACKUP_AGE_IDENTITY_FILE}:/run/secrets/backup-age.key:ro" \
  backup restaurar.sh "/backup/${BACKUP_NAME}"
unset PGPASSWORD

IMAGE_TAG="${RESTORE_TAG}" compose up -d --wait
