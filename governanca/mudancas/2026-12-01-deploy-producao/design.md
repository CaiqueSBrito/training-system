# Design — empacotamento, topologia de produção, CI e runbook de deploy

Decisões de projeto: [ADR-0019](../../../docs/adr/0019-topologia-producao.md) (topologia) e [ADR-0020](../../../docs/adr/0020-papeis-banco.md) (papéis do banco). Este documento é a **interface concreta** que T-033 (imagens e pilha), T-034 (CI) e T-035 (runbook e prova) usam. Valores de segredo nunca aparecem aqui nem em arquivo versionado.

## Contexto

- As apps leem a configuração de um arquivo `.env` **se existir** e, por cima dele, do ambiente do processo (`training_lineage.config.database_url`, `training_llm.read_settings`, `ApiSettings.from_env`, `WorkerSettings.from_env`). Nos contêineres **não há `.env`**: tudo vem do ambiente do serviço, e nenhuma mudança de código é necessária.
- `api` e `worker` recusam banco fora da revisão esperada e nunca migram; a migração é `training_lineage.migrate(engine, 'head')`.
- A `apps/web` já encaminha `/api/:path*` para `${TRAINING_API_ORIGIN}/:path*` em desenvolvimento (rewrite e rota proxy); em produção o Caddy faz isso antes (ADR-0019, item 3).
- Não existe rota de saúde dedicada na API nem processo HTTP no worker (ADR-0019, Consequências).

## Decisão

### 1. Arquivos e responsáveis

| Arquivo | Tarefa | Conteúdo |
| --- | --- | --- |
| `apps/api/Dockerfile` | T-033 | imagem da `api`, também usada pelo `migrate` (item 2) |
| `apps/worker/Dockerfile` | T-033 | imagem do `worker` |
| `apps/web/Dockerfile` | T-033 | imagem da `web` (Next `standalone`) |
| `.dockerignore` (raiz) e `apps/*/.dockerignore` | T-033 | exclui `.env*` (menos `.env*.example`), `.git`, `.venv`, `node_modules`, `governanca/`, `evals/`, testes e caches |
| `infra/compose.prod.yaml` | T-033 | serviços, redes, volumes, limites e healthchecks deste design |
| `infra/Caddyfile` | T-033 | borda (item 6) |
| `infra/postgres/initdb/10-papeis.sh` | T-033 | criação idempotente dos papéis e do banco (ADR-0020, item 4.1) |
| `infra/postgres/grants.sql` | T-033 | matriz de privilégios do papel de execução (ADR-0020, itens 2 e 3) |
| `infra/migrate/migrar.py` | T-033 | entrada do serviço `migrate`: Alembic `head` → grants → verificação |
| `infra/backup/Dockerfile` | T-033 | imagem do `backup` (item 2) |
| `infra/backup/backup.sh`, `infra/backup/restaurar.sh` | T-033 | parte de dados, executada **dentro** do contêiner `backup` (item 9) |
| `infra/backup/backup-host.sh`, `infra/backup/restaurar-host.sh`, `infra/backup/systemd/training-backup.{service,timer}` | T-033 | orquestração **no host** com `docker compose` e agendamento diário (item 9) |
| `.env.production.example` | T-033 | todas as variáveis do item 4, sem valores |
| `infra/tests/` | T-033 | verificações automatizadas de DEP-IMG/TOP/PRX/BD/SEG/BKP |
| `.github/workflows/` | T-034 | CI (item 10) |
| `docs/operacao/deploy.md` | T-035 | runbook |
| `apps/web/next.config.ts` (`output: "standalone"`) | papel `frontend`, pedido pela T-033 ao orquestrador | única mudança fora de `infra/` exigida pela topologia |

### 2. Imagens

Registro: GHCR do repositório `CaiqueSBrito/training-system` (proposta). Etiqueta = SHA completo do commit; `main` também recebe `latest` só para conveniência humana, nunca referenciada pelo compose.

| Imagem | Base de runtime | Usuário | Conteúdo de runtime | Usada por |
| --- | --- | --- | --- | --- |
| `ghcr.io/caiquesbrito/training-system/api` | Python 3.13 slim (Debian), por digest | `10001:10001` sem shell de login | venv do uv com `training-api` e pacotes do workspace (`uv sync --frozen --no-dev --package training-api`), pesos do reranker na revisão fixada em `training_retrieval.reranker.REVISION`, `packages/retrieval/calibration/bge-v1.json`, `infra/postgres/grants.sql` e `infra/migrate/migrar.py` | `api` e `migrate` |
| `ghcr.io/caiquesbrito/training-system/worker` | Python 3.13 slim (Debian), por digest | `10001:10001` | venv com `training-worker`; modelos do Docling baixados no build | `worker` |
| `ghcr.io/caiquesbrito/training-system/web` | Node LTS em vigor (≥ 20.9, exigido pelo Next 16) slim/alpine, por digest | `node` (não root) | só `.next/standalone`, `.next/static` e `public/` | `web` |
| `ghcr.io/caiquesbrito/training-system/backup` | a mesma imagem `postgres:17.x-alpine` do `app-postgres`, pelo mesmo digest (o `pg_dump`/`pg_restore` têm a mesma versão principal do servidor) | `70:70` (`postgres` da imagem) | `pg_dump`, `pg_restore`, `psql` da imagem; `curl` e `jq` instalados por `apk` com versão fixada; `sha256sum`, `date`, `find` do busybox; `infra/backup/backup.sh` e `infra/backup/restaurar.sh` | `backup` |

- Multi-stage: estágio de build com uv/npm; estágio final sem compilador, sem uv, sem npm, sem `.env`.
- `HF_HUB_OFFLINE=1` e `TRANSFORMERS_OFFLINE=1` no runtime de `api` e `worker`: os pesos vêm da camada da imagem; sem rede externa o reranker carrega (DEP-IMG-001, cenário 2).
- O `migrate` roda a imagem da `api` com outro comando, para que o código das migrações, a matriz de grants e a cabeça do Alembic sejam do mesmo commit que a `api` e o `worker` (as quatro imagens saem do mesmo SHA).
- Toda imagem base e a do Caddy são fixadas por tag e digest, publicadas há 7 dias ou mais (ADR-0007).

### 3. Serviços

| Serviço | Imagem | Comando | Redes | Porta interna | Depende de (condição) | `mem_limit` | `restart` | `stop_grace_period` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `app-postgres` | `postgres:17.x-alpine` (mesma linha do dev, por digest) | padrão | `backend` | 5432 | — | 2g | `unless-stopped` | 60s |
| `qdrant` | `qdrant/qdrant:v1.20.x` (mesma linha do dev, por digest) | padrão | `backend` | 6333 (HTTP) | — | 2g | `unless-stopped` | 60s |
| `migrate` | `…/api:<sha>` | `python /app/infra/migrate/migrar.py` | `backend` | — | `app-postgres` (`service_healthy`) | 512m | `"no"` | 30s |
| `api` | `…/api:<sha>` | `uvicorn training_api.app:app_from_env --factory --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips 172.30.10.10 --timeout-graceful-shutdown 230 --no-server-header` | `edge`, `backend`, `egress` | 8000 | `migrate` (`service_completed_successfully`), `qdrant` (`service_healthy`) | 4g | `unless-stopped` | 240s |
| `worker` | `…/worker:<sha>` | `training-worker` | `backend`, `egress` | — | `migrate` (`service_completed_successfully`), `qdrant` (`service_healthy`) | 5g | `unless-stopped` | 600s |
| `web` | `…/web:<sha>` | `node server.js` | `edge` | 3000 | `api` (`service_healthy`) | 512m | `unless-stopped` | 30s |
| `caddy` | `caddy:2.x-alpine` por digest | `caddy run --config /etc/caddy/Caddyfile --adapter caddyfile` | `edge` (IP fixo `172.30.10.10`) | 80, 443, admin 2019 só em `127.0.0.1` do contêiner | `web` e `api` (`service_healthy`) | 256m | `unless-stopped` | 30s |
| `backup` (perfil `ops`) | `…/backup:<sha>` | `backup.sh` (ou `restaurar.sh <diretório>` na restauração) | `backend` | — | `app-postgres` e `qdrant` (`service_healthy`) | 512m | `"no"` | — |
| perfil `langfuse` | as imagens fixadas da `infra/compose.yaml` | idem | `observability` (+ `api`/`worker` entram nela só com o perfil) | idem, sem `ports:` | idem | ClickHouse 4g; demais conforme a medição | `unless-stopped` | — |

- Redes: `edge` (bridge, sub-rede `172.30.10.0/24`), `backend` (`internal: true`), `egress` (bridge comum, saída para a internet), `observability` (`internal: true`, só no perfil).
- Só o `caddy` tem `ports:` no host: `80:80` e `443:443` (TCP). Nenhum outro serviço publica porta.
- Endurecimento comum de `api`, `worker`, `web`, `migrate`: `read_only: true` com `tmpfs` em `/tmp` (`api` 64m, `worker` 512m, `web` 64m), `cap_drop: [ALL]`, `security_opt: [no-new-privileges:true]`. O `caddy` usa `cap_drop: [ALL]` e `cap_add: [NET_BIND_SERVICE]`. Se algum processo precisar escrever fora do `tmpfs`, a T-033 registra o caminho e o motivo em vez de desligar o `read_only`.
- Volumes: `app_postgres_data` → `/var/lib/postgresql/data`; `qdrant_data` → `/qdrant/storage`; `qdrant_snapshots` → `/qdrant/snapshots`; `caddy_data` → `/data`; `caddy_config` → `/config`; volumes do Langfuse no perfil. Diretório de backup do host (`/var/backups/training-system`, dono `70:70`, modo 0700) montado em `/backup` só no serviço `backup` (item 9). O contêiner `backup` **não** recebe o socket do Docker.

### 4. Variáveis de ambiente por serviço (sem valores)

Todas vêm do ambiente do servidor (arquivo `.env.production` fora do repositório, modo 0600, lido pelo `docker compose --env-file`), documentadas em `.env.production.example`. Cada serviço recebe **só** as suas, por `environment:` explícito, nunca por `env_file:` inteiro. Obrigatórias usam `${VAR:?…}` no compose, que falha nomeando a variável (DEP-SEG-001).

| Serviço | Variáveis | Segredo? |
| --- | --- | --- |
| `app-postgres` | `POSTGRES_USER`←`APP_POSTGRES_ADMIN_USER`, `POSTGRES_PASSWORD`←`APP_POSTGRES_ADMIN_PASSWORD`, `POSTGRES_DB`←`postgres`; para o initdb: `APP_POSTGRES_DB`, `APP_POSTGRES_MIGRATOR_USER`, `APP_POSTGRES_MIGRATOR_PASSWORD`, `APP_POSTGRES_APP_USER`, `APP_POSTGRES_APP_PASSWORD`; `TZ=UTC`, `PGTZ=UTC` | as três senhas |
| `migrate` | `APP_POSTGRES_HOST=app-postgres`, `APP_POSTGRES_PORT=5432`, `APP_POSTGRES_DB`, `APP_POSTGRES_USER`←`APP_POSTGRES_MIGRATOR_USER`, `APP_POSTGRES_PASSWORD`←`APP_POSTGRES_MIGRATOR_PASSWORD`, `APP_POSTGRES_APP_USER` (nome do papel que recebe os grants) | senha de migração |
| `api` | `APP_POSTGRES_HOST`, `APP_POSTGRES_PORT`, `APP_POSTGRES_DB`, `APP_POSTGRES_USER`←`APP_POSTGRES_APP_USER`, `APP_POSTGRES_PASSWORD`←`APP_POSTGRES_APP_PASSWORD`; `QDRANT_URL=http://qdrant:6333`; `GEMINI_API_KEY`, `OPENROUTER_API_KEY`; `GENERATION_MODEL`, `INPUT_JUDGE_MODEL`, `OUTPUT_JUDGE_MODEL`, `EMBEDDING_MODEL`, `EMBEDDING_DIM`, `EMBEDDING_FORMAT_VERSION`, `RERANKER_MODEL`, `PROMPT_SOURCE=offline`, `CHAT_RERANKER_CALIBRATION=/app/packages/retrieval/calibration/bge-v1.json`, `LLM_TIMEOUT_SECONDS`, `CHAT_MAX_INPUT_CHARS`, `CHAT_MAX_ITEMS`; `API_ATTEMPT_KEY_SECRET`, `API_CSRF_SECRET` (obrigatório; ao menos 32 bytes aleatórios; distinto de `API_ATTEMPT_KEY_SECRET`; o mesmo em todas as réplicas; ADR-0017 item 7, emenda de 2026-12-01), `API_COOKIE_SECURE=true`, `API_DOCS_ENABLED=false` e os `API_*` opcionais de `ApiSettings` (sessão, limites de login/cadastro, chat, documentos, hash); `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`; com o perfil `langfuse`: `LANGFUSE_HOST`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_TRACING_ENVIRONMENT=production`, `LANGFUSE_RELEASE=<sha>` | `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `API_ATTEMPT_KEY_SECRET`, `API_CSRF_SECRET`, senha de execução, `LANGFUSE_SECRET_KEY` |
| `worker` | as `APP_POSTGRES_*` do papel de execução (como a `api`); `QDRANT_URL`; `GEMINI_API_KEY`, `OPENROUTER_API_KEY`; `INGESTION_JUDGE_MODEL`, `EMBEDDING_MODEL`, `EMBEDDING_DIM`, `EMBEDDING_FORMAT_VERSION`, `LLM_TIMEOUT_SECONDS`; `WORKER_CONCURRENCY`, `WORKER_DOCX_MAX_ENTRADAS`, `WORKER_DOCX_MAX_TOTAL_BYTES`, `WORKER_DOCX_MAX_RAZAO` e os limites opcionais `WORKER_MEMORY_BYTES`, `WORKER_CPU_SECONDS`, `WORKER_FILE_BYTES`, `WORKER_WALL_SECONDS`, `WORKER_DOCUMENT_TIMEOUT`, `WORKER_MAX_NUM_PAGES`, `WORKER_MAX_FILE_SIZE`; `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`; Langfuse como a `api`, só no perfil | chaves dos provedores, senha de execução, `LANGFUSE_SECRET_KEY` |
| `web` | `NODE_ENV=production`, `PORT=3000`, `HOSTNAME=0.0.0.0`, `NEXT_TELEMETRY_DISABLED=1`, `TRAINING_API_ORIGIN=http://api:8000` | nenhum |
| `caddy` | `SITE_ADDRESS` (domínio público; `localhost` na prova local), `ACME_EMAIL`, `CADDY_TLS` (`internal` na prova local, vazio em produção) | nenhum |
| `backup` | `PGHOST=app-postgres`, `PGDATABASE`←`APP_POSTGRES_DB`, `PGUSER`←`APP_POSTGRES_MIGRATOR_USER`, `PGPASSWORD`←`APP_POSTGRES_MIGRATOR_PASSWORD`, `QDRANT_URL=http://qdrant:6333`, `BACKUP_DIR=/backup`, `IMAGE_TAG` (vai para o `manifest.json`), `BACKUP_KEEP_DAILY` (padrão 7), `BACKUP_KEEP_WEEKLY` (padrão 4) | senha de migração |
| interpolação do compose (não é variável de contêiner, salvo no `backup`) | `IMAGE_TAG` (obrigatória, SHA completo do commit; usada em `…/api:${IMAGE_TAG}`, `…/worker:${IMAGE_TAG}`, `…/web:${IMAGE_TAG}`, `…/backup:${IMAGE_TAG}`) | não |
| perfil `langfuse` | as `LANGFUSE_*` da `infra/compose.yaml` | as da `infra/compose.yaml` |

- `API_CSRF_SECRET`: a `api` hoje só recusa valor ausente ou vazio (`training_api.config.csrf_secret`). O mínimo de 32 bytes e a diferença em relação a `API_ATTEMPT_KEY_SECRET` são exigência de operação. O runbook (T-035) gera os dois com um gerador aleatório de pelo menos 32 bytes, e a verificação de segredos da T-033 confere ambos os pontos sem imprimir valores. Se o código passar a validá-los, a mudança é do papel `rag-backend`.
- `WORKER_MEMORY_BYTES` (padrão 4 GiB, limite do subprocesso de parse) precisa ficar abaixo do `mem_limit` do `worker` (5 GiB); a T-033 confere.
- `API_PASSWORD_HASH_CONCURRENCY` não fica no padrão (núcleos da VM): valor explícito pequeno (2) para o Argon2 caber nos 4 GiB da `api` junto com o reranker.
- Os modelos (`*_MODEL`, `EMBEDDING_*`) recebem os mesmos valores do `.env` de desenvolvimento validados até aqui; trocar modelo continua exigindo o humano (AGENTS.md, regra 4).

### 5. Papéis do banco (ADR-0020)

| Papel | Variáveis | Quem usa | Dono de |
| --- | --- | --- | --- |
| administrador | `APP_POSTGRES_ADMIN_USER`/`_PASSWORD` | `app-postgres` (initdb) e o operador | — (superusuário) |
| migração | `APP_POSTGRES_MIGRATOR_USER`/`_PASSWORD` (sugestão de nome: `training_migrator`) | `migrate`, `backup` | banco da aplicação, esquema `public`, todos os objetos |
| execução | `APP_POSTGRES_APP_USER`/`_PASSWORD` (sugestão: `training_app`) | `api`, `worker` | nada |

- `CONNECTION LIMIT`: execução 60 (pools da `api` ≈ 10 da autenticação + 4 do chat + engines da linhagem; `worker` 6 com `WORKER_CONCURRENCY=1`); migração 5. `max_connections` do Postgres fica no padrão (100).
- `migrar.py` (serviço `migrate`), em ordem, saindo com código ≠ 0 na primeira falha e sem imprimir credenciais: (1) `training_lineage.migrate(engine, 'head')`; (2) aplica `grants.sql` numa transação, substituindo o nome do papel de execução por identificador citado (`psycopg.sql.Identifier`), nunca por interpolação de texto; (3) verifica: cabeça do Alembic igual à do código; papel de execução sem objeto próprio, sem `TRUNCATE`/`TRIGGER`/`REFERENCES`, sem `CREATE` em `public`, sem `TEMPORARY` no banco, sem `EXECUTE` fora da lista da ADR-0020; toda tabela de `public` coberta pela matriz.

### 6. Borda (Caddyfile)

Comportamento exigido (a sintaxe exata é da T-033):

- Bloco global: `email {$ACME_EMAIL}`; `servers` com `timeouts` de `read_body` 60s, `read_header` 10s, `write` 0 (sem limite de escrita, para o SSE) e `idle` 5m; `admin localhost:2019`; HTTP/3 desligado (`protocols h1 h2`).
- Site `{$SITE_ADDRESS}`, com `tls internal` quando `CADDY_TLS=internal`. HTTP → HTTPS é o comportamento automático do Caddy para um site com nome; a T-033 prova com uma requisição em `http://` (DEP-PRX-001, cenário 2).
- `header Strict-Transport-Security "max-age=31536000"` (sem `includeSubDomains`/`preload` até o humano decidir o domínio).
- `handle_path /api/*`:
  - `request_body { max_size 21MiB }` (unidade binária, igual aos 21 MiB da ADR-0019; `21MB` no Caddy seria decimal, 21 000 000 bytes);
  - `reverse_proxy api:8000` com `flush_interval -1`, `transport http { dial_timeout 5s; response_header_timeout 60s; read_timeout 300s; write_timeout 300s }`;
  - sem `encode`.
- `handle` (demais rotas): `encode zstd gzip` e `reverse_proxy web:3000`.
- Regra de manutenção: `read_timeout`/`write_timeout` ≥ `API_CHAT_TURN_TIMEOUT_SECONDS + 120`.

### 7. Healthchecks

| Serviço | Teste | Intervalo / timeout / tentativas / início |
| --- | --- | --- |
| `app-postgres` | `pg_isready -U "$POSTGRES_USER" -d postgres` | 5s / 5s / 12 / 10s |
| `qdrant` | `GET /readyz` = 200 (mesmo teste da `infra/compose.yaml`) | 5s / 5s / 12 / 5s |
| `migrate` | — (execução única; o sucesso é o código de saída 0) | — |
| `api` | `python -c` com `urllib` em `http://127.0.0.1:8000/openapi.json` = 200 | 10s / 5s / 6 / 180s (carga do reranker) |
| `worker` | `python -c` que conecta com o papel de execução e confere uma linha em `procrastinate_workers` com `last_heartbeat` nos últimos 60 s | 30s / 10s / 3 / 120s |
| `web` | `node -e` com `fetch('http://127.0.0.1:3000/')` e status < 500 | 10s / 5s / 6 / 20s |
| `caddy` | `wget -q --spider http://127.0.0.1:2019/config/` | 10s / 5s / 6 / 5s |

### 8. Ordem de subida e atualização

1. `app-postgres`, `qdrant` → saudáveis.
2. `migrate` → código 0 (DEP-TOP-001: com banco vazio, a cabeça termina na última migração; se falha, `api`/`worker` não sobem, porque dependem de `service_completed_successfully`).
3. `api`, `worker` → saudáveis.
4. `web` → saudável.
5. `caddy`.

Comando único: `docker compose -f infra/compose.prod.yaml --env-file <arquivo> up -d --wait`. Atualização: backup (`backup-host.sh`, item 9), `IMAGE_TAG=<novo sha>`, `up -d --wait`; o `migrate` roda de novo (no-op se já em `head`). Reversão: `IMAGE_TAG=<sha anterior>` e, se a versão nova migrou, restauração do backup feito antes (as migrações têm downgrade, mas os downgrades que recusam apagar dados podem impedir a descida; o runbook trata o backup como caminho padrão).

### 9. Backup e restauração (DEP-BKP-001)

**Quem faz o quê.** O contêiner `backup` só lida com dados: fala com o Postgres e com a API HTTP do Qdrant e escreve em `/backup`. Ele não recebe o socket do Docker e não para nem inicia serviços. Parar e religar serviços é papel de um script **no host**, chamado por um `systemd timer`, que usa `docker compose`.

**Backup diário** (`infra/backup/backup-host.sh`, chamado por `training-backup.service`/`.timer`, uma vez por dia):

1. `docker compose stop worker`. O SIGTERM espera o job corrente até o `stop_grace_period` (600 s); um job interrompido à força é recuperado pelo heartbeat e pela reconciliação do worker (README da `apps/worker`). Com o worker parado, nada escreve no Qdrant: só a ingestão e a reconciliação, ambas do worker, escrevem no índice; o chat só lê. Os envios continuam aceitos pela `api` e ficam na fila.
2. `docker compose --profile ops run --rm backup` (o `backup.sh` dentro do contêiner):
   1. cria `${BACKUP_DIR}/<AAAAMMDDTHHMMSSZ>/` com modo 0700;
   2. **Qdrant primeiro**: lê a versão (`GET /`) e as coleções (`GET /collections`; o nome de cada coleção é a `embedding_key` da ingestão). Para cada coleção: `POST /collections/{c}/snapshots`, lê o nome em `result.name`, baixa com `GET /collections/{c}/snapshots/{nome}` para `qdrant/<c>.snapshot` e apaga o snapshot do servidor com `DELETE /collections/{c}/snapshots/{nome}`. O `DELETE` fica num `trap` e roda também quando o download falha, para não acumular snapshots no volume `qdrant_snapshots`. Se a resposta trouxer `result.checksum`, ele é comparado com o SHA-256 do arquivo baixado;
   3. **Postgres depois**: `pg_dump -Fc` com o papel de migração. O `pg_dump` lê tudo num único instantâneo transacional, então o dump é consistente sem parar a `api`;
   4. lê a revisão do Alembic (`psql -At -c 'SELECT version_num FROM alembic_version'`);
   5. grava `manifest.json` com o horário UTC, `IMAGE_TAG`, a versão do Qdrant, a revisão do Alembic, a lista de coleções e o SHA-256 de cada arquivo; arquivos 0600;
   6. aplica a retenção (`BACKUP_KEEP_DAILY` diários e `BACKUP_KEEP_WEEKLY` semanais, contando só diretórios com `manifest.json` válido).
3. `docker compose start worker`. Fica num `trap` do script do host e roda mesmo quando o passo 2 falha.
4. Se o passo 2 falhar, o script sai com código ≠ 0, e o `OnFailure=` da unidade registra o erro no journal. Como avisar o operador é decisão do runbook.

**Por que Qdrant antes do Postgres** (segunda proteção, além do worker parado): a ingestão grava e confirma os chunks no Postgres antes de escrever o ponto no Qdrant, e grava o `index_ack` só depois (`training_ingestion.protocol`, fases `persisted` → `indexing` → `index_ack`). Com o snapshot do Qdrant tirado antes do dump, todo ponto do snapshot tem o chunk no dump. Se algo escrever no índice fora do worker, a única divergência possível é o Postgres à frente do Qdrant: um chunk ou `index_ack` sem ponto. Isso se detecta comparando `index_ack` com os IDs de ponto e se repara pela reconciliação do índice derivado (ADR-0015). O contrário, ponto sem chunk, não ocorre.

**Saída**: `${BACKUP_DIR}/<AAAAMMDDTHHMMSSZ>/` com `app-postgres.dump`, `qdrant/<coleção>.snapshot` (um por coleção) e `manifest.json`. No host, `/var/backups/training-system` pertence a `70:70` com modo 0700.

**Retenção e cópia**: 7 diários e 4 semanais no host. A cópia fora da VM é obrigatória e cifrada, com destino escolhido pelo humano (runbook). O backup contém dados pessoais (LGPD).

**Disco**: durante o passo 2.2 cada coleção ocupa espaço duas vezes no host, uma no volume `qdrant_snapshots` e outra em `/backup`, até o `DELETE`. O runbook confere o espaço livre antes.

**Restauração** (`infra/backup/restaurar-host.sh <diretório>`, no host), numa pilha nova ou com volumes vazios:

1. `docker compose down` (se houver pilha) e confirmação explícita do operador antes de remover os volumes `app_postgres_data`, `qdrant_data` e `qdrant_snapshots`.
2. `docker compose up -d --wait app-postgres qdrant`: o initdb cria os papéis e o banco vazio, e o Qdrant sobe vazio.
3. `docker compose --profile ops run --rm backup restaurar.sh /backup/<diretório>` (dentro do contêiner):
   1. confere os SHA-256 do `manifest.json`;
   2. confere a compatibilidade do Qdrant: a documentação oficial só aceita restaurar um snapshot na mesma versão secundária ou na seguinte (ex.: de 1.20.x para 1.20.y ou 1.21.x). Fora disso, recusa e para;
   3. restaura cada coleção pela API de upload, `POST /collections/{c}/snapshots/upload?priority=snapshot`, com o arquivo no campo multipart `snapshot`. A coleção é criada, e `priority=snapshot` é o que a documentação exige para recuperar numa coleção nova;
   4. `pg_restore --no-owner --no-acl --exit-on-error --single-transaction` com o papel de migração no banco vazio. Os objetos ficam com dono `training_migrator`; os grants não vêm do dump, porque o nome do papel de execução pode ser outro na pilha nova.
4. `IMAGE_TAG=<IMAGE_TAG do manifest> docker compose up -d --wait`: o `migrate` encontra a revisão restaurada, reaplica e verifica os grants (ADR-0020), e só então sobem `api`, `worker`, `web` e `caddy`.
5. Conferência (T-035): o usuário entra, vê o documento pronto, conversa sobre ele e consulta a linhagem do turno (cenário do DEP-BKP-001). Também compara `index_ack` com os pontos de cada coleção: zero diferenças é o esperado, porque o worker estava parado.

**Caminhos de restauração do Qdrant descartados aqui**: `PUT /collections/{c}/snapshots/recover` com `location` `file://` exige o arquivo dentro do sistema de arquivos do contêiner do Qdrant, o que pediria montar `/backup` nele. A flag de partida `--snapshot <arquivo>:<coleção>` exige mudar o comando do serviço só para a restauração. O snapshot completo do storage (`POST /snapshots`) só se restaura pela flag `--storage-snapshot` na partida, sem API. Fonte: documentação oficial do Qdrant, página "Snapshots" (`qdrant.tech/documentation/snapshots/`), consultada em 2026-12-02.

### 10. Interface com a T-034 (CI)

- Jobs: `uv run validar-governanca`; `uv sync --all-packages --frozen` e `uv run pytest` com serviços `postgres` e `qdrant` nas mesmas versões fixadas do compose; `npm ci`, `npm run lint`, `npm run typecheck`, `npx vitest run` e `npm run build` em `apps/web`; `docker build` das quatro imagens (`api`, `worker`, `web`, `backup`); os testes de `infra/tests/` que não exigem a pilha inteira.
- Publicação: só em push para `main` e só depois de todos os jobs verdes, com as etiquetas do item 2. Pull request nunca publica.
- Segredos de provedores de LLM **não** entram no CI; testes que exigem provedor real ficam fora do CI e continuam com evidência própria (status exato, AGENTS.md regra 5).

### 11. Interface com a T-035 (runbook e prova)

- A prova local usa o `compose.prod.yaml` sem alterações, com `SITE_ADDRESS=localhost`, `CADDY_TLS=internal` e a CA interna do Caddy confiada no navegador da prova.
- A T-035 mede e registra o pico de memória de cada serviço durante a jornada (`docker stats`), confirmando ou ajustando os limites do item 3 (ADR-0019, item 2).
- A T-035 cronometra a restauração (item 9): esse é o RTO declarado no runbook.

## Alternativas consideradas

| Opção | Por que não |
| --- | --- |
| Rota `/health` nova na API para o healthcheck | exige mudança de código do papel `rag-backend` fora do escopo; `/openapi.json` existe e prova processo e roteamento; a melhoria fica registrada na ADR-0019 |
| `env_file: .env.production` em todos os serviços | cada serviço receberia todos os segredos (o `web` teria a chave do Gemini); `environment:` explícito por serviço limita a exposição |
| `migrate` como imagem própria | uma imagem a mais no CI; a da `api` já tem o código das migrações no mesmo commit |
| Grants montados do checkout do repositório na VM | a matriz poderia divergir da cabeça do Alembic da imagem; dentro da imagem os dois vêm do mesmo SHA |
| `pg_dumpall` com papéis | levaria hashes de senha dos papéis para o backup; os papéis são recriados pelo initdb com as senhas do ambiente |
| Backup com a pilha inteira parada | indisponibilidade a cada backup; parar só o `worker`, o único que escreve no Qdrant, basta para a coerência entre as duas cópias |
| Contêiner `backup` com o socket do Docker para parar o `worker` | o socket dá controle de root sobre o host a um contêiner que guarda a senha do papel de migração; a orquestração fica no host, no `systemd` |
| Backup sem parar nada (só a ordem Qdrant → Postgres) | deixaria possível o Postgres à frente do Qdrant e dependeria da reconciliação do índice na restauração; a ordem fica como segunda proteção, não como única |
| Snapshot completo do storage do Qdrant (`POST /snapshots`) | só se restaura pela flag `--storage-snapshot` na partida, sem API; o snapshot por coleção se restaura pela API e mantém o contêiner do Qdrant inalterado |

## Contratos afetados

`packages/contracts`: nenhum. Nenhuma rota, modelo ou OpenAPI muda.

## Consequências

- As apps não mudam de código; a única alteração fora de `infra/` e `.github/` é `output: "standalone"` em `apps/web/next.config.ts`, do papel `frontend`.
- O papel `rag-backend`, dono das migrações, passa a manter `infra/postgres/grants.sql` junto com cada migração que cria tabela ou função (ADR-0020); a verificação do `migrate` falha alto se esquecer.
- A ordem e as condições do item 8 são o que a T-033 prova para DEP-TOP-001; o Caddyfile do item 6 é o que a T-033 e a T-035 provam para DEP-PRX-001; os papéis do item 5 e a verificação do `migrar.py` são o que a T-033 prova para DEP-BD-001.
