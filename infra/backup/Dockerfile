# Imagem do serviço backup (ADR-0020, DEP-BKP-001, design.md §2 e §9, R5, M1, B10).
# Usa a mesma imagem e digest do app-postgres para manter pg_dump/pg_restore na mesma versão principal.
FROM docker.io/postgres:17.11-alpine@sha256:e5d2edd28b1f8d40a0a6c0c9cdc545b19b56a0d5d88f94bc11a97d970d4700d0

# Versões fixadas (carência >= 7 dias verificada no APKINDEX Alpine v3.24 em 2026-12-02, ADR-0007):
# - curl=8.23.0-r0 (2026-10-25T15:48:10Z)
# - jq=1.8.2-r0 (2026-09-01T23:48:59Z)
# - age=1.3.2-r1 (2026-10-14T09:20:18Z)
RUN apk add --no-cache curl=8.23.0-r0 jq=1.8.2-r0 age=1.3.2-r1

COPY infra/backup/backup.sh /usr/local/bin/backup.sh
COPY infra/backup/restaurar.sh /usr/local/bin/restaurar.sh
RUN chmod 0755 /usr/local/bin/backup.sh /usr/local/bin/restaurar.sh

USER 70:70
ENTRYPOINT []
CMD ["backup.sh"]
