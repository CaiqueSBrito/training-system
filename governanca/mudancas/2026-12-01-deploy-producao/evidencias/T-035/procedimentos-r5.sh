#!/usr/bin/env bash
# Script executado na prova focal R5 dos procedimentos corrigidos do runbook (T-035).
# Produziu evidencias/T-035/procedimentos-r5.txt em pilha descartavel (sem segredos reais).
set -euo pipefail

EVID_OUT="governanca/mudancas/2026-12-01-deploy-producao/evidencias/T-035/procedimentos-r5.txt"
TMP_DIR="$(mktemp -d /tmp/t035-r5-XXXXXX)"
PROJ_A="ts-t035-r5-src-$$"
PROJ_B="ts-t035-r5-dst-$$"
ENV_FILE="$TMP_DIR/.env.r5"
BKP_DIR="$TMP_DIR/backups"
KEY_BAD="$TMP_DIR/bad-0600.key"
KEY_SAFE_DIR="$TMP_DIR/training-restore"
mkdir -p "$BKP_DIR" "$KEY_SAFE_DIR"
chmod 0777 "$BKP_DIR" "$KEY_SAFE_DIR"

cleanup() {
  docker compose -p "$PROJ_A" -f infra/compose.prod.yaml --env-file "$ENV_FILE" --profile ops down -v --remove-orphans >/dev/null 2>&1 || true
  docker compose -p "$PROJ_B" -f infra/compose.prod.yaml --env-file "$ENV_FILE" --profile ops down -v --remove-orphans >/dev/null 2>&1 || true
  docker run --rm -u 0:0 -v "$TMP_DIR:/work" --entrypoint sh ghcr.io/caiquesbrito/training-system/backup:t033-local-test -c 'rm -rf /work/training-restore /work/backups/*' >/dev/null 2>&1 || true
  rm -rf "$TMP_DIR" >/dev/null 2>&1 || true
}
trap cleanup EXIT

# Garante que o shell do host nao tem variaveis APP_POSTGRES_* exportadas
unset APP_POSTGRES_ADMIN_USER APP_POSTGRES_APP_USER APP_POSTGRES_MIGRATOR_USER APP_POSTGRES_BACKUP_USER || true

AGE_OUT="$(docker run --rm --entrypoint age-keygen ghcr.io/caiquesbrito/training-system/backup:t033-local-test 2>&1)"
AGE_PUB="$(printf '%s\n' "$AGE_OUT" | sed -n 's/^# public key: //p' | head -n1)"
AGE_SEC="$(printf '%s\n' "$AGE_OUT" | grep '^AGE-SECRET-KEY-1' | head -n1)"

ADMIN_PW="$(openssl rand -hex 16)"
MIG_PW="$(openssl rand -hex 16)"
APP_PW_OLD="$(openssl rand -hex 16)"
APP_PW_NEW="$(openssl rand -hex 16)"
BKP_PW="$(openssl rand -hex 16)"
QDRANT_KEY="$(openssl rand -hex 16)"
ATTEMPT_SEC="$(openssl rand -hex 32)"
CSRF_SEC="$(openssl rand -hex 32)"

cat > "$ENV_FILE" <<EOF
IMAGE_TAG=t033-local-test
SITE_ADDRESS=localhost
ACME_EMAIL=ops@example.com
CADDY_TLS=internal
APP_POSTGRES_DB=training_r5
APP_POSTGRES_ADMIN_USER=custom_admin_r5
APP_POSTGRES_ADMIN_PASSWORD=${ADMIN_PW}
APP_POSTGRES_MIGRATOR_USER=custom_migrator_r5
APP_POSTGRES_MIGRATOR_PASSWORD=${MIG_PW}
APP_POSTGRES_APP_USER=custom_app_r5
APP_POSTGRES_APP_PASSWORD=${APP_PW_OLD}
APP_POSTGRES_BACKUP_USER=custom_backup_r5
APP_POSTGRES_BACKUP_PASSWORD=${BKP_PW}
QDRANT_API_KEY=${QDRANT_KEY}
GEMINI_API_KEY=unused-in-r5-focal-test
OPENROUTER_API_KEY=unused-in-r5-focal-test
GENERATION_MODEL=gemini-2.5-flash
INPUT_JUDGE_MODEL=gemini-2.5-flash
OUTPUT_JUDGE_MODEL=openrouter/qwen/qwen-2.5-72b-instruct
INGESTION_JUDGE_MODEL=gemini-2.5-flash
EMBEDDING_MODEL=gemini-embedding-2
EMBEDDING_DIM=3072
EMBEDDING_FORMAT_VERSION=fmt-v1
RERANKER_MODEL=BAAI/bge-reranker-v2-m3
API_ATTEMPT_KEY_SECRET=${ATTEMPT_SEC}
API_CSRF_SECRET=${CSRF_SEC}
API_COOKIE_SECURE=true
API_DOCS_ENABLED=false
API_PASSWORD_HASH_CONCURRENCY=2
API_CHAT_TURN_TIMEOUT_SECONDS=180
WORKER_CONCURRENCY=1
WORKER_MEMORY_BYTES=4294967296
WORKER_DOCX_MAX_BYTES=26214400
WORKER_DOCX_MAX_ENTRIES=2000
WORKER_DOCX_MAX_UNCOMPRESSED_BYTES=104857600
WORKER_CPU_SECONDS=120
WORKER_FILE_BYTES=104857600
WORKER_WALL_SECONDS=300
WORKER_DOCUMENT_TIMEOUT=300
WORKER_MAX_NUM_PAGES=150
WORKER_MAX_FILE_SIZE=26214400
BACKUP_HOST_DIR=${BKP_DIR}
BACKUP_AGE_RECIPIENT=${AGE_PUB}
BACKUP_KEEP_DAILY=7
BACKUP_KEEP_WEEKLY=4
EOF
chmod 0600 "$ENV_FILE"

{
  echo "=== Prova focal dos procedimentos corrigidos do runbook (T-035 R5) ==="
  echo "Data: $(date -Iseconds)"
  echo "Commit: $(git rev-parse --short HEAD)"
  echo "Projetos descartáveis: $PROJ_A (origem) e $PROJ_B (destino)"
  echo ""

  echo "--- Preparação: subir app-postgres, qdrant e migrate na pilha A ---"
  docker compose -p "$PROJ_A" -f infra/compose.prod.yaml --env-file "$ENV_FILE" up -d --wait app-postgres qdrant
  docker compose -p "$PROJ_A" -f infra/compose.prod.yaml --env-file "$ENV_FILE" run --rm migrate
  echo "migrate exit=0"

  docker compose -p "$PROJ_A" -f infra/compose.prod.yaml --env-file "$ENV_FILE" --profile ops run --rm --no-deps --entrypoint sh backup -c \
    'curl -fsS -H "api-key: $QDRANT_API_KEY" -H "Content-Type: application/json" -X PUT "$QDRANT_URL/collections/gemini-embedding-2@3072@fmt-v1" -d "{\"vectors\":{\"size\":4,\"distance\":\"Cosine\"}}" >/dev/null'
  echo "Coleção Qdrant criada: gemini-embedding-2@3072@fmt-v1"

  docker compose -p "$PROJ_A" -f infra/compose.prod.yaml --env-file "$ENV_FILE" --profile ops run --rm -v "$BKP_DIR:/backup" backup
  BKP_NAME="$(ls -1 "$BKP_DIR" | head -n1)"
  echo "Backup cifrado gerado: $BKP_NAME"
  echo ""

  echo "=================================================================="
  echo "PROCEDIMENTO 1 (R1): Chave privada age 0400 dono 70:70 + pré-checagem + restauração por arquivo montado"
  echo "=================================================================="

  printf '%s\n' "$AGE_SEC" > "$KEY_BAD"
  chmod 0600 "$KEY_BAD"
  echo "[1A] Controle negativo: chave 0600 pertencente ao operador ($(stat -c '%a %u:%g' "$KEY_BAD")) montada :ro no contêiner backup (UID 70):"
  set +e
  BAD_OUT="$(docker compose -p "$PROJ_A" -f infra/compose.prod.yaml --env-file "$ENV_FILE" --profile ops run --rm --no-deps --entrypoint sh \
    -v "$KEY_BAD:/run/secrets/backup-age.key:ro" \
    -v "$BKP_DIR:/backup:ro" \
    backup -c "age -d -i /run/secrets/backup-age.key '/backup/${BKP_NAME}/app-postgres.dump.age' >/dev/null" 2>&1)"
  BAD_RC=$?
  set -e
  echo "exit=$BAD_RC"
  echo "$BAD_OUT"
  rm -f "$KEY_BAD"
  if [ "$BAD_RC" -eq 0 ]; then
    echo "ERRO INESPERADO: controle negativo deveria ter falhado!"
    exit 1
  fi
  echo ""

  printf '%s\n' "$AGE_SEC" | docker run --rm -i -u 0:0 -v "$KEY_SAFE_DIR:/dst" --entrypoint sh \
    ghcr.io/caiquesbrito/training-system/backup:t033-local-test -c \
    'umask 077 && cat > /dst/backup-age.key && chown 70:70 /dst /dst/backup-age.key && chmod 0700 /dst && chmod 0400 /dst/backup-age.key'
  echo "[1B] Chave instalada com dono 70:70 e modo 0400 (sem permissão para grupo/outros):"
  stat -c 'dir:  %a %u:%g' "$KEY_SAFE_DIR"
  docker run --rm -u 0:0 -v "$KEY_SAFE_DIR:/dst:ro" --entrypoint sh \
    ghcr.io/caiquesbrito/training-system/backup:t033-local-test -c 'stat -c "file: %a %u:%g" /dst/backup-age.key'

  echo "[1C] Pré-checagem de leitura e decifragem pelo UID 70 (antes de qualquer operação destrutiva):"
  docker compose -p "$PROJ_A" -f infra/compose.prod.yaml --env-file "$ENV_FILE" --profile ops run --rm --no-deps --entrypoint sh \
    -v "$KEY_SAFE_DIR/backup-age.key:/run/secrets/backup-age.key:ro" \
    -v "$BKP_DIR:/backup:ro" \
    backup -c "age -d -i /run/secrets/backup-age.key '/backup/${BKP_NAME}/app-postgres.dump.age' >/dev/null && echo 'PREFLIGHT_OK: UID 70 leu e decifrou app-postgres.dump.age'"

  echo "[1D] Restauração na pilha B limpa via BACKUP_AGE_IDENTITY_FILE=/run/secrets/backup-age.key (:ro):"
  docker compose -p "$PROJ_B" -f infra/compose.prod.yaml --env-file "$ENV_FILE" up -d --wait app-postgres qdrant
  export PGPASSWORD="$MIG_PW"
  docker compose -p "$PROJ_B" -f infra/compose.prod.yaml --env-file "$ENV_FILE" --profile ops run --rm \
    -e "PGUSER=custom_migrator_r5" \
    -e PGPASSWORD \
    -e "BACKUP_AGE_IDENTITY_FILE=/run/secrets/backup-age.key" \
    -v "$KEY_SAFE_DIR/backup-age.key:/run/secrets/backup-age.key:ro" \
    -v "$BKP_DIR:/backup:ro" \
    backup restaurar.sh "/backup/${BKP_NAME}"
  unset PGPASSWORD
  echo "restaurar.sh exit=0"

  RESTORED_REV="$(docker compose -p "$PROJ_B" -f infra/compose.prod.yaml --env-file "$ENV_FILE" exec -T app-postgres \
    sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" psql -U "$POSTGRES_USER" -d "$APP_POSTGRES_DB" -tAc "SELECT version_num FROM alembic_version;"')"
  RESTORED_COLS="$(docker compose -p "$PROJ_B" -f infra/compose.prod.yaml --env-file "$ENV_FILE" --profile ops run --rm --no-deps --entrypoint sh backup -c \
    'curl -fsS -H "api-key: $QDRANT_API_KEY" "$QDRANT_URL/collections" | jq -r ".result.collections[].name"')"
  echo "Pilha B alembic_version restaurada: $RESTORED_REV"
  echo "Pilha B coleções Qdrant restauradas: $RESTORED_COLS"
  echo ""

  echo "=================================================================="
  echo "PROCEDIMENTO 2 (R2): Rotação de senha do Postgres sem variável no host e sem senha em argv"
  echo "=================================================================="
  echo "[2A] Verificação no shell do host: APP_POSTGRES_ADMIN_USER=${APP_POSTGRES_ADMIN_USER:-<unset>}, APP_POSTGRES_APP_USER=${APP_POSTGRES_APP_USER:-<unset>}"

  echo "[2B] Executando rotação interativa via \\password dentro de app-postgres (sem senha em argv):"
  python3 - "$PROJ_A" "$ENV_FILE" "$APP_PW_NEW" <<'PY'
import os, pty, select, subprocess, sys, time

proj, env_file, new_pw = sys.argv[1], sys.argv[2], sys.argv[3]
cmd = [
    "docker", "compose", "-p", proj,
    "-f", "infra/compose.prod.yaml",
    "--env-file", env_file,
    "exec", "app-postgres",
    "sh", "-c", 'PGPASSWORD="$POSTGRES_PASSWORD" exec psql -U "$POSTGRES_USER" -d postgres -c "\\password $APP_POSTGRES_APP_USER"',
]
master, slave = pty.openpty()
proc = subprocess.Popen(cmd, stdin=slave, stdout=slave, stderr=slave, close_fds=True)
os.close(slave)

buf = b""
sent = 0
deadline = time.monotonic() + 30.0
while time.monotonic() < deadline:
    r, _, _ = select.select([master], [], [], 0.2)
    if r:
        try:
            chunk = os.read(master, 4096)
        except OSError:
            break
        if not chunk:
            break
        buf += chunk
        if sent == 0 and b"Enter new password" in buf:
            os.write(master, (new_pw + "\n").encode())
            sent = 1
        elif sent == 1 and b"Enter it again" in buf:
            os.write(master, (new_pw + "\n").encode())
            sent = 2
    if proc.poll() is not None:
        break

os.close(master)
rc = proc.wait(timeout=10)
text = buf.decode("utf-8", errors="replace").replace(new_pw, "<REDACTED>")
print(f"psql \\password exit={rc}")
print(text.strip())
if rc != 0:
    sys.exit(rc)
PY

  echo "[2C] Teste de autenticação com senha antiga (esperado falhar):"
  set +e
  OLD_OUT="$(docker compose -p "$PROJ_A" -f infra/compose.prod.yaml --env-file "$ENV_FILE" exec -T -e "PGPASSWORD=$APP_PW_OLD" app-postgres \
    sh -c 'psql -h 127.0.0.1 -U "$APP_POSTGRES_APP_USER" -d "$APP_POSTGRES_DB" -tAc "SELECT current_user;"' 2>&1)"
  OLD_RC=$?
  set -e
  echo "old_pw_exit=$OLD_RC ($(printf '%s' "$OLD_OUT" | head -n1))"
  if [ "$OLD_RC" -eq 0 ]; then
    echo "ERRO: senha antiga ainda autenticou!"
    exit 1
  fi

  echo "[2D] Teste de autenticação com senha nova (esperado sucesso):"
  NEW_USER="$(docker compose -p "$PROJ_A" -f infra/compose.prod.yaml --env-file "$ENV_FILE" exec -T -e "PGPASSWORD=$APP_PW_NEW" app-postgres \
    sh -c 'psql -h 127.0.0.1 -U "$APP_POSTGRES_APP_USER" -d "$APP_POSTGRES_DB" -tAc "SELECT current_user;"')"
  echo "new_pw_exit=0 current_user=$NEW_USER"

  echo ""
  echo "=== RESULTADO FINAL: ambos os procedimentos (R1 e R2) PASSARAM em pilha descartável ==="
} > "$EVID_OUT" 2>&1
