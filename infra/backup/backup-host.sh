#!/bin/sh
# Orquestração no host do backup diário (design.md §9): para worker, roda contêiner backup, religa worker.
set -eu

COMPOSE_FILE="${COMPOSE_FILE:-infra/compose.prod.yaml}"
ENV_FILE="${ENV_FILE:-/etc/training-system/.env.production}"

compose() {
  docker compose -f "${COMPOSE_FILE}" --env-file "${ENV_FILE}" "$@"
}

restart_worker() {
  compose start worker || true
}

trap restart_worker EXIT INT TERM

compose stop worker
compose --profile ops run --rm backup
