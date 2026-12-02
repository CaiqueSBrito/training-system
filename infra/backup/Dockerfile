# Imagem do serviço backup (ADR-0020, DEP-BKP-001, design.md §2 e §9).
# Usa a mesma imagem e digest do app-postgres para manter pg_dump/pg_restore na mesma versão principal.
FROM docker.io/postgres:17.11-alpine@sha256:e5d2edd28b1f8d40a0a6c0c9cdc545b19b56a0d5d88f94bc11a97d970d4700d0

RUN apk add --no-cache curl jq

COPY infra/backup/backup.sh /usr/local/bin/backup.sh
COPY infra/backup/restaurar.sh /usr/local/bin/restaurar.sh
RUN chmod 0755 /usr/local/bin/backup.sh /usr/local/bin/restaurar.sh

USER 70:70
ENTRYPOINT []
CMD ["backup.sh"]
