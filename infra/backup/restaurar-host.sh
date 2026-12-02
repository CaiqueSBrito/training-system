#!/bin/sh
# Orquestração no host da restauração em pilha nova ou volumes limpos (design.md §9).
set -eu

if [ "$#" -ne 1 ]; then
  echo "Uso: restaurar-host.sh <nome_ou_caminho_do_diretorio_de_backup>" >&2
  exit 2
fi

BACKUP_NAME="$(basename "$1")"
COMPOSE_FILE="${COMPOSE_FILE:-infra/compose.prod.yaml}"
ENV_FILE="${ENV_FILE:-/etc/training-system/.env.production}"
BACKUP_HOST_DIR="${BACKUP_HOST_DIR:-/var/backups/training-system}"

MANIFEST_HOST="${BACKUP_HOST_DIR%/}/${BACKUP_NAME}/manifest.json"
if [ ! -f "${MANIFEST_HOST}" ]; then
  echo "ERRO: manifest.json não encontrado em ${MANIFEST_HOST}" >&2
  exit 1
fi

compose() {
  docker compose -f "${COMPOSE_FILE}" --env-file "${ENV_FILE}" "$@"
}

if [ "${CONFIRM_WIPE_VOLUMES:-}" != "SIM" ]; then
  echo "ATENÇÃO: esta operação derruba a pilha atual e remove os volumes de dados (Postgres e Qdrant)." >&2
  echo "Defina CONFIRM_WIPE_VOLUMES=SIM para prosseguir." >&2
  exit 2
fi

compose down -v --remove-orphans
compose up -d --wait app-postgres qdrant
compose --profile ops run --rm backup restaurar.sh "/backup/${BACKUP_NAME}"

RESTORE_TAG="$(sed -n 's/.*"image_tag":[[:space:]]*"\([^"]*\)".*/\1/p' "${MANIFEST_HOST}" | head -n1)"
if [ -n "${RESTORE_TAG}" ] && [ "${RESTORE_TAG}" != "unknown" ]; then
  IMAGE_TAG="${RESTORE_TAG}" compose up -d --wait
else
  compose up -d --wait
fi
