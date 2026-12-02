#!/bin/sh
# Criação idempotente dos papéis de migração, execução e backup, banco da aplicação e endurecimento pg_hba (ADR-0020, B7, B12).
set -eu

: "${APP_POSTGRES_DB:?Defina APP_POSTGRES_DB}"
: "${APP_POSTGRES_MIGRATOR_USER:?Defina APP_POSTGRES_MIGRATOR_USER}"
: "${APP_POSTGRES_MIGRATOR_PASSWORD:?Defina APP_POSTGRES_MIGRATOR_PASSWORD}"
: "${APP_POSTGRES_APP_USER:?Defina APP_POSTGRES_APP_USER}"
: "${APP_POSTGRES_APP_PASSWORD:?Defina APP_POSTGRES_APP_PASSWORD}"
: "${APP_POSTGRES_BACKUP_USER:?Defina APP_POSTGRES_BACKUP_USER}"
: "${APP_POSTGRES_BACKUP_PASSWORD:?Defina APP_POSTGRES_BACKUP_PASSWORD}"

psql -v ON_ERROR_STOP=1 \
  --username "$POSTGRES_USER" \
  --dbname postgres \
  -v app_db="$APP_POSTGRES_DB" \
  -v mig_user="$APP_POSTGRES_MIGRATOR_USER" \
  -v mig_pass="$APP_POSTGRES_MIGRATOR_PASSWORD" \
  -v app_user="$APP_POSTGRES_APP_USER" \
  -v app_pass="$APP_POSTGRES_APP_PASSWORD" \
  -v bkp_user="$APP_POSTGRES_BACKUP_USER" \
  -v bkp_pass="$APP_POSTGRES_BACKUP_PASSWORD" <<'EOSQL'
SELECT format(
  'CREATE ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 5 PASSWORD %L',
  :'mig_user', :'mig_pass'
)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'mig_user') \gexec

SELECT format(
  'ALTER ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 5 PASSWORD %L',
  :'mig_user', :'mig_pass'
) \gexec

SELECT format(
  'CREATE ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT CONNECTION LIMIT 60 PASSWORD %L',
  :'app_user', :'app_pass'
)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'app_user') \gexec

SELECT format(
  'ALTER ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT CONNECTION LIMIT 60 PASSWORD %L',
  :'app_user', :'app_pass'
) \gexec

SELECT format(
  'CREATE ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS INHERIT CONNECTION LIMIT 5 PASSWORD %L',
  :'bkp_user', :'bkp_pass'
)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'bkp_user') \gexec

SELECT format(
  'ALTER ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS INHERIT CONNECTION LIMIT 5 PASSWORD %L',
  :'bkp_user', :'bkp_pass'
) \gexec

SELECT format('GRANT pg_read_all_data TO %I', :'bkp_user') \gexec

SELECT format(
  'CREATE DATABASE %I OWNER %I',
  :'app_db', :'mig_user'
)
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'app_db') \gexec

SELECT format('REVOKE CONNECT, TEMPORARY ON DATABASE %I FROM PUBLIC', :'app_db') \gexec
SELECT format('GRANT CONNECT, TEMPORARY ON DATABASE %I TO %I', :'app_db', :'mig_user') \gexec
SELECT format('GRANT CONNECT ON DATABASE %I TO %I', :'app_db', :'app_user') \gexec
SELECT format('GRANT CONNECT ON DATABASE %I TO %I', :'app_db', :'bkp_user') \gexec

-- B12: revoga CONNECT e TEMPORARY de PUBLIC nos bancos padrão postgres e template1.
REVOKE CONNECT, TEMPORARY ON DATABASE postgres FROM PUBLIC;
REVOKE CONNECT, TEMPORARY ON DATABASE template1 FROM PUBLIC;
EOSQL

# B7: recusa autenticação do superusuário fora do socket Unix local.
# Escapa aspas duplas se presentes no nome do superusuário.
ESCAPED_ADMIN="$(printf '%s' "$POSTGRES_USER" | sed 's/"/""/g')"
cat > "${PGDATA}/pg_hba.conf" <<EOF
# Gerado por 10-papeis.sh (B7): superusuário permitido somente via socket Unix local.
local   all             "${ESCAPED_ADMIN}"                      scram-sha-256
local   all             all                                     scram-sha-256
host    all             "${ESCAPED_ADMIN}"      0.0.0.0/0       reject
host    all             "${ESCAPED_ADMIN}"      ::0/0           reject
host    all             all                     0.0.0.0/0       scram-sha-256
host    all             all                     ::0/0           scram-sha-256
EOF
chmod 0600 "${PGDATA}/pg_hba.conf"
