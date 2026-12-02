# Runbook de deploy e operação — Training System

Este documento é o runbook operacional completo da pilha de produção do Training System (requisito `DEP-RUN-001`, [ADR-0019](../adr/0019-topologia-producao.md) e [ADR-0020](../adr/0020-papeis-banco.md)).

Todos os comandos abaixo correspondem diretamente aos artefatos versionados em `infra/compose.prod.yaml`, `infra/compose.langfuse.yaml`, `infra/Caddyfile`, `infra/migrate/migrar.py`, `infra/postgres/initdb/10-papeis.sh`, `infra/postgres/grants.sql`, `infra/backup/` e `.env.production.example`.

---

## 1. Pré-requisitos e provisionamento da VM

### 1.1 Requisitos da máquina

- **Arquitetura e região**: 1 VM Linux **x86-64** em região no **Brasil (São Paulo)**, garantindo que contas, documentos enviados, chunks, índices do Qdrant e linhagem permaneçam em território nacional (LGPD, ADR-0019 §1). O código e as imagens são neutros de provedor.
- **Dimensionamento mínimo**:
  - Sem perfil `langfuse`: **8 vCPU, 16 GiB de RAM, 100 GiB de SSD**.
  - Com perfil `langfuse` ligado: **32 GiB de RAM** (ClickHouse, Redis, MinIO e Postgres do Langfuse).
- **Software no host**:
  - Docker Engine com plugin Docker Compose v2 (`docker compose version`).
  - `openssl` (para geração local de segredos).
  - `systemd` (para agendamento do backup diário).
  - Nenhuma dependência Python ou Node da aplicação é instalada diretamente no host.

### 1.2 Rede, DNS e firewall

- Aponte o registro DNS `A` (e opcionalmente `AAAA`) do domínio (`SITE_ADDRESS`) para o IP público da VM antes da primeira subida com ACME.
- Libere no firewall de entrada **apenas**:
  - `80/tcp` (redirecionamento permanente HTTP → HTTPS e desafio HTTP-01 do ACME pelo Caddy);
  - `443/tcp` (HTTPS servido pelo Caddy);
  - `22/tcp` (SSH restrito aos IPs administrativos).
- Nenhum outro serviço publica porta no host: `app-postgres` (`5432`), `qdrant` (`6333`), `api` (`8000`), `web` (`3000`) e o perfil `langfuse` permanecem em redes internas Docker (`backend`, `edge`, `observability`).

### 1.3 Diretórios no host

```bash
sudo install -d -m 0755 /opt/training-system
sudo install -d -m 0700 /etc/training-system
sudo install -d -o 70 -g 70 -m 0700 /var/backups/training-system
```

Clone ou posicione o repositório (ou o pacote contendo `infra/` e `.env.production.example`) em `/opt/training-system`. O diretório `/var/backups/training-system` pertence ao UID/GID `70:70` (usuário `postgres` da imagem `backup`), com permissão `0700`.

---

## 2. Conformidade LGPD e cláusulas-padrão da ANPD (ação obrigatória do humano)

> **Item obrigatório do controlador humano (fora de automação):** antes de liberar o ambiente para usuários reais, o controlador deve formalizar a base legal e os mecanismos de transferência internacional de dados conforme a **Resolução CD/ANPD nº 19/2024**.

- **Dados mantidos no Brasil**: contas (`app_user`), sessões (`auth_access_token`), documentos enviados, chunks, vetores no Qdrant e registros de linhagem residem na VM em São Paulo.
- **Transferência internacional via provedores de LLM**: a aplicação envia trechos de documentos e mensagens do chat às APIs do **Google (Gemini)** e do **OpenRouter** (juiz de saída). A adoção das cláusulas-padrão da ANPD (ou outro mecanismo válido previsto na Resolução CD/ANPD nº 19/2024) nos contratos com esses provedores é responsabilidade exclusiva do controlador humano.
- **Proteção dos backups**: os arquivos gerados em `/var/backups/training-system` (`app-postgres.dump` e snapshots do Qdrant) contêm dados pessoais. A cópia fora da VM deve ser cifrada em repouso e em trânsito, em destino contratado e aprovado pelo humano.

---

## 3. Segredos e variáveis de ambiente (sem valores)

O modelo completo sem segredos está versionado em `.env.production.example`. Nenhum segredo real pode entrar no Git, em imagens Docker ou em logs.

### 3.1 Criação do arquivo de ambiente fora do repositório

```bash
sudo cp /opt/training-system/.env.production.example /etc/training-system/.env.production
sudo chmod 0600 /etc/training-system/.env.production
```

### 3.2 Geração e preenchimento das variáveis obrigatórias

Gere valores aleatórios independentes (mínimo 32 bytes) com `openssl`:

```bash
openssl rand -hex 32
```

Preencha em `/etc/training-system/.env.production` (o `infra/compose.prod.yaml` usa `${VAR:?…}` e recusa subir caso qualquer obrigatória falte):

| Grupo | Variáveis | Regras |
| --- | --- | --- |
| Versão das imagens | `IMAGE_TAG` | SHA completo do commit publicado em `ghcr.io/caiquesbrito/training-system/{api,worker,web,backup}` |
| Borda Caddy | `SITE_ADDRESS`, `ACME_EMAIL`, `CADDY_TLS` | Em produção, deixe `CADDY_TLS=` vazio (ACME automático). Na prova local sem domínio, use `SITE_ADDRESS=localhost` e `CADDY_TLS=internal`. |
| Postgres (4 papéis, ADR-0020) | `APP_POSTGRES_DB`, `APP_POSTGRES_ADMIN_USER`, `APP_POSTGRES_ADMIN_PASSWORD`, `APP_POSTGRES_MIGRATOR_USER`, `APP_POSTGRES_MIGRATOR_PASSWORD`, `APP_POSTGRES_APP_USER`, `APP_POSTGRES_APP_PASSWORD`, `APP_POSTGRES_BACKUP_USER`, `APP_POSTGRES_BACKUP_PASSWORD` | Quatro senhas distintas. `ADMIN` vai só para `app-postgres`; `MIGRATOR` para `migrate` e `pg_restore` na restauração; `APP` para `api`/`worker`; `BACKUP` (somente leitura) para o serviço `backup` no `pg_dump`. |
| Qdrant | `QDRANT_API_KEY` | Obrigatória (`openssl rand -hex 32`); protege a API HTTP do Qdrant e é compartilhada apenas por `qdrant`, `api`, `worker` e `backup`. |
| Provedores de LLM | `GEMINI_API_KEY`, `OPENROUTER_API_KEY` | Chaves obtidas nos painéis do Google e OpenRouter. |
| Modelos | `GENERATION_MODEL`, `INPUT_JUDGE_MODEL`, `OUTPUT_JUDGE_MODEL`, `INGESTION_JUDGE_MODEL`, `EMBEDDING_MODEL`, `EMBEDDING_DIM`, `EMBEDDING_FORMAT_VERSION`, `RERANKER_MODEL` | Manter os valores validados do `.env.production.example`; troca de modelo exige aprovação humana. |
| Segurança da API | `API_ATTEMPT_KEY_SECRET`, `API_CSRF_SECRET`, `API_COOKIE_SECURE`, `API_DOCS_ENABLED`, `API_PASSWORD_HASH_CONCURRENCY`, `API_CHAT_TURN_TIMEOUT_SECONDS` | `API_ATTEMPT_KEY_SECRET` e `API_CSRF_SECRET` **distintos** e ≥ 32 bytes; `API_COOKIE_SECURE=true` e `API_DOCS_ENABLED=false` fixados em produção; `API_PASSWORD_HASH_CONCURRENCY=2`. |
| Worker | `WORKER_CONCURRENCY`, `WORKER_MEMORY_BYTES`, `WORKER_DOCX_*`, `WORKER_CPU_SECONDS`, `WORKER_FILE_BYTES`, `WORKER_WALL_SECONDS`, `WORKER_DOCUMENT_TIMEOUT`, `WORKER_MAX_NUM_PAGES`, `WORKER_MAX_FILE_SIZE` | `WORKER_MEMORY_BYTES` (`4294967296`, 4 GiB) deve permanecer abaixo do `mem_limit` de `5g` do serviço `worker`. |
| Backup cifrado (`age`) | `BACKUP_HOST_DIR`, `BACKUP_AGE_RECIPIENT`, `BACKUP_KEEP_DAILY`, `BACKUP_KEEP_WEEKLY` | `BACKUP_AGE_RECIPIENT` recebe **somente a chave pública** (`age1...`); a chave privada fica com o humano fora da VM e entra apenas na restauração (`BACKUP_AGE_IDENTITY_FILE`). Padrões: `/var/backups/training-system`, `7` diários, `4` semanais. |
| Langfuse (perfil opcional) | `LANGFUSE_HOST`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_NEXTAUTH_SECRET`, `LANGFUSE_SALT`, `LANGFUSE_ENCRYPTION_KEY`, `LANGFUSE_POSTGRES_*`, `LANGFUSE_CLICKHOUSE_*`, `LANGFUSE_REDIS_AUTH`, `LANGFUSE_MINIO_ROOT_*` | Todos os segredos são **obrigatórios** (sem valores padrão) quando o perfil `langfuse` está ativo. |

> **Regra de manutenção do Caddy (`infra/Caddyfile`)**: se `API_CHAT_TURN_TIMEOUT_SECONDS` for alterado acima de `180`, aumente `read_timeout` e `write_timeout` em `infra/Caddyfile` no mesmo deploy para manter `>= API_CHAT_TURN_TIMEOUT_SECONDS + 120`.

---

## 4. Primeira subida e verificação de saúde

### 4.1 Autenticação no GHCR (se o registro estiver privado) e download das imagens

```bash
cd /opt/training-system
docker compose -f infra/compose.prod.yaml --env-file /etc/training-system/.env.production pull
```

### 4.2 Subida ordenada da pilha (`DEP-TOP-001`)

```bash
docker compose -f infra/compose.prod.yaml --env-file /etc/training-system/.env.production up -d --wait
```

Ordem imposta pelo `infra/compose.prod.yaml`:

1. `app-postgres` (executa `infra/postgres/initdb/10-papeis.sh` na inicialização de volume vazio) e `qdrant` atingem estado `healthy`.
2. `migrate` executa `python /app/infra/migrate/migrar.py` (Alembic até `head` + grants + verificação) e encerra com código `0` (`service_completed_successfully`).
3. `api` e `worker` sobem apenas após `migrate` concluir com sucesso e `qdrant` estar saudável.
4. `web` sobe após `api` estar saudável (`GET http://127.0.0.1:8000/openapi.json` = 200).
5. `caddy` sobe após `api` e `web` estarem saudáveis.

### 4.3 Verificação de saúde e borda (`DEP-PRX-001`)

```bash
# Estado e healthchecks dos serviços
docker compose -f infra/compose.prod.yaml --env-file /etc/training-system/.env.production ps

# Redirecionamento HTTP -> HTTPS (esperado 301 ou 308 para https://<SITE_ADDRESS>/)
curl -I "http://${SITE_ADDRESS}/"

# Resposta HTTPS da aplicação web e cabeçalho HSTS
curl -I "https://${SITE_ADDRESS}/"
```

### 4.4 Prova local sem domínio público

Para validar a pilha localmente sem domínio público:

1. Defina `SITE_ADDRESS=localhost` e `CADDY_TLS=internal` no arquivo de ambiente da prova.
2. Suba a pilha com `docker compose -f infra/compose.prod.yaml --env-file <arquivo> up -d --wait`.
3. Extraia a CA interna do Caddy para confiar no certificado local:
   ```bash
   docker compose -f infra/compose.prod.yaml --env-file <arquivo> exec -T caddy \
     cat /data/caddy/pki/authorities/local/root.crt > /tmp/caddy-local-root.crt
   ```
4. Percorra a jornada completa através de `https://localhost/`: cadastro (`/api/auth/register`), login com cookie `__Host-training_session` (`/api/auth/login`), envio de documento (`/api/documents`), espera do `worker` até `pronto`, turno de chat SSE incremental (`/api/chat`) e consulta à linhagem (`/api/lineage/turns/{id}` e `/api/lineage/items/{id}`).

### 4.5 Observabilidade opcional (`--profile langfuse`)

Somente em VM com **32 GiB de RAM ou mais** e com todos os segredos `LANGFUSE_*` preenchidos em `/etc/training-system/.env.production` (não há senhas padrão no Compose):

```bash
docker compose \
  -f infra/compose.prod.yaml \
  -f infra/compose.langfuse.yaml \
  --env-file /etc/training-system/.env.production \
  --profile langfuse up -d --wait
```

O overlay `infra/compose.langfuse.yaml` conecta `api` e `worker` à rede interna `observability`, aguarda `langfuse-web` saudável e injeta `LANGFUSE_HOST=http://langfuse-web:3000`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_TRACING_ENVIRONMENT=production` e `LANGFUSE_RELEASE=${IMAGE_TAG}`. O `langfuse-web` não publica porta no host; acesse a UI administrativamente via túnel SSH na VM apontando para o IP interno de `langfuse-web:3000`.

### 4.6 Medição de memória na prova local

Medições obtidas via `docker stats --no-stream` (amostragem a cada 2 s) nas provas locais da T-035 em 2026-12-02 (`T035_IMAGE_TAG=t033-local-test`):

- **R1** (`evidencias/T-035/r1-docker-stats.jsonl`): cobriu subida completa, cadastro, login, upload, ingestão real até `pronto` e chat SSE até E4 (interrompido por HTTP `503` externo do Gemini antes do reranker E7).
- **R2 com PyTorch CPU** (`evidencias/T-035/r2-docker-stats.jsonl`, commit `89bea71`): cobriu subida completa (com 4 papéis Postgres e `QDRANT_API_KEY`), cadastro, login, upload e tentativa de ingestão pelo `worker` (interrompida em ~5,5 s por `estado='falhou', motivo='erro_interno'`).
- **R3 completa até linhagem** (`evidencias/T-035/docker-stats.jsonl`, commit `393f536`, `api` com estágio de modelos separado e `worker` com `opentelemetry-api`): cobriu subida completa, cadastro, login, upload, ingestão real até `pronto`, **turno completo de chat SSE E1–E12 + `final` (`status='ok'`, `76.6855s`, incluindo reranker BGE em E7)** e consulta à linhagem, interrompida no passo de backup (seção 7.5).

| Serviço | Pico R1 | Pico R2 | Pico R3 (com E7/reranker) | Limite (`compose.prod.yaml`) | Maior % do limite |
| --- | --- | --- | --- | --- | --- |
| `api` | `390.7 MiB` | `215.5 MiB` | `2.35 GiB` (`2406.4 MiB`) | `4 GiB` | `58.75%` |
| `worker` | `785.1 MiB` | `618.6 MiB` | `589.7 MiB` | `5 GiB` | `15.33%` |
| `web` | `36.23 MiB` | `94.99 MiB` | `107.5 MiB` | `512 MiB` | `20.99%` |
| `caddy` | `17.66 MiB` | `49.49 MiB` | `51.68 MiB` | `256 MiB` | `20.19%` |
| `app-postgres` | `48.93 MiB` | `54.41 MiB` | `69.02 MiB` | `2 GiB` | `3.37%` |
| `qdrant` | `72.61 MiB` | `98.13 MiB` | `98.64 MiB` | `2 GiB` | `4.82%` |

Todos os serviços permaneceram bem abaixo do limite de alerta de 85% do `mem_limit` definido na ADR-0019 — inclusive a `api` com o reranker BGE carregado em E7 (`58.75%` de `4 GiB`). A soma dos picos da R3 foi de ~`3.25 GiB` frente aos `16 GiB` da VM mínima.

---

## 5. Migração de banco de dados (`DEP-BD-001`, ADR-0020)

- O serviço `migrate` roda `python /app/infra/migrate/migrar.py` usando a imagem da `api` na mesma `IMAGE_TAG`, conectado como `APP_POSTGRES_MIGRATOR_USER` (dono do banco e do esquema `public`, `NOSUPERUSER`, `CONNECTION LIMIT 5`).
- O que `migrar.py` executa em cada subida:
  1. `training_lineage.migration.migrate(engine, "head")`;
  2. aplicação transacional e idempotente de `infra/postgres/grants.sql` para `APP_POSTGRES_APP_USER`;
  3. seis checagens obrigatórias: cabeça do Alembic igual à do código; zero objetos em `public` pertencentes ao papel de execução; zero privilégios `TRUNCATE`/`TRIGGER`/`REFERENCES`; sem `CREATE` em `public` nem `TEMPORARY` no banco; todas as tabelas de `public` cobertas pela matriz; `EXECUTE` concedido exatamente às 10 funções da Procrastinate listadas na ADR-0020.
- Se qualquer verificação falhar, `migrar.py` termina com código `1` e `api`/`worker` não iniciam.
- Para inspecionar o log da última migração:
  ```bash
  docker compose -f infra/compose.prod.yaml --env-file /etc/training-system/.env.production logs migrate
  ```
- **Migração de um banco pré-existente** (criado com papel único de desenvolvimento para o modelo de 3 papéis):
  1. Crie os papéis executando `infra/postgres/initdb/10-papeis.sh` como administrador.
  2. Transfira a propriedade dos objetos existentes:
     ```sql
     REASSIGN OWNED BY <papel_antigo> TO training_migrator;
     ```
  3. Execute o serviço `migrate`:
     ```bash
     docker compose -f infra/compose.prod.yaml --env-file /etc/training-system/.env.production run --rm migrate
     ```

---

## 6. Atualização sem perda

1. Execute um backup pré-atualização e anote o nome do diretório `<AAAAMMDDTHHMMSSZ>` gerado:
   ```bash
   /opt/training-system/infra/backup/backup-host.sh
   ```
2. Atualize `IMAGE_TAG` em `/etc/training-system/.env.production` para o novo SHA completo publicado no GHCR.
3. Baixe as novas imagens e reaplique a pilha:
   ```bash
   cd /opt/training-system
   docker compose -f infra/compose.prod.yaml --env-file /etc/training-system/.env.production pull
   docker compose -f infra/compose.prod.yaml --env-file /etc/training-system/.env.production up -d --wait
   ```
   O serviço `migrate` roda novamente antes de recriar `api` e `worker` (no-op se o esquema já estiver na última revisão).
4. Confira saúde e logs:
   ```bash
   docker compose -f infra/compose.prod.yaml --env-file /etc/training-system/.env.production ps
   docker compose -f infra/compose.prod.yaml --env-file /etc/training-system/.env.production logs --tail 50 migrate api worker
   ```

---

## 7. Backup cifrado (`age`) e restauração (`DEP-BKP-001`)

### 7.1 Geração e guarda da chave `age` (ação do humano)

Os backups são cifrados assimetricamente com `age` antes de tocar `/var/backups/training-system`:

1. **Fora da VM** (estação segura ou cofre do humano), gere o par de chaves:
   ```bash
   age-keygen -o backup-age.key
   chmod 0600 backup-age.key
   ```
2. Copie **apenas a chave pública** (`# public key: age1...`) para `BACKUP_AGE_RECIPIENT` em `/etc/training-system/.env.production`.
3. **Nunca armazene `backup-age.key` (chave privada `AGE-SECRET-KEY-1...`) na VM nem no `.env.production`**. Ela permanece sob custódia do humano e é transferida temporariamente apenas durante um procedimento de restauração (removida logo após concluir).

### 7.2 Execução do backup no host

O script `/opt/training-system/infra/backup/backup-host.sh`:

1. para apenas o serviço `worker` (`docker compose stop worker`, aguardando o job em curso até o `stop_grace_period` de `600s`; a `api` segue recebendo requisições e enfileirando uploads);
2. executa `docker compose --profile ops run --rm backup` (`infra/backup/backup.sh` dentro do contêiner `backup`, `USER 70:70`, sem socket do Docker):
   - cria `/backup/<AAAAMMDDTHHMMSSZ>/` com modo `0700`;
   - autentica no Qdrant com `QDRANT_API_KEY`, tira snapshot de cada coleção primeiro, valida checksum, cifra com `age -r "$BACKUP_AGE_RECIPIENT"` em `qdrant/<colecao>.snapshot.age` (`0600`), apaga o temporário e remove o snapshot remoto do Qdrant num `trap`;
   - executa `pg_dump -Fc | age -r "$BACKUP_AGE_RECIPIENT"` conectado com o papel somente leitura `APP_POSTGRES_BACKUP_USER` gravando direto em `app-postgres.dump.age` (`0600`, nunca em texto claro em `/backup`);
   - grava `manifest.json` (`0600`) com `created_at_utc`, `image_tag`, `alembic_revision`, `qdrant_version`, `encryption: "age"`, `collections` e `files` (SHA-256 de cada arquivo `.age`);
   - aplica retenção portável (`BACKUP_KEEP_DAILY=7`, `BACKUP_KEEP_WEEKLY=4` para domingos);
3. religa o `worker` automaticamente num `trap` (`EXIT INT TERM`), mesmo se o backup falhar.

- **Espaço livre antes de backup manual**: durante o passo do Qdrant, cada coleção ocupa espaço temporariamente no volume `qdrant_snapshots`, em `/tmp` durante a cifra e em `/var/backups/training-system`. Verifique espaço livre antes com `df -h /var/backups/training-system /var/lib/docker`.

### 7.3 Agendamento diário via `systemd`

Instale e ative as unidades versionadas em `infra/backup/systemd/`:

```bash
sudo cp /opt/training-system/infra/backup/systemd/training-backup.service /etc/systemd/system/
sudo cp /opt/training-system/infra/backup/systemd/training-backup.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now training-backup.timer
systemctl list-timers training-backup.timer
```

O timer dispara diariamente às `03:30:00 UTC` (`Persistent=true`, `RandomizedDelaySec=15m`) e registra saída no `journald` (`journalctl -u training-backup.service`).

- **Cópia fora da VM**: replique `/var/backups/training-system` (já cifrado com `age`) para o armazenamento externo definido pelo controlador humano.

### 7.4 Restauração em pilha nova ou volumes limpos

O script `/opt/training-system/infra/backup/restaurar-host.sh` exige confirmação explícita (`CONFIRM_WIPE_VOLUMES=SIM`) e o caminho no host da chave privada `age` (`BACKUP_AGE_IDENTITY_FILE`, trazida temporariamente pelo humano):

```bash
cd /opt/training-system
CONFIRM_WIPE_VOLUMES=SIM \
BACKUP_AGE_IDENTITY_FILE=/tmp/backup-age.key \
/opt/training-system/infra/backup/restaurar-host.sh <AAAAMMDDTHHMMSSZ>
```

> Em testes locais que usam a etiqueta `t033-local-test` (fora de SHA-1 de 40 caracteres), é necessário acrescentar `ALLOW_LOCAL_TEST_IMAGE_TAG=1`. Ao final da restauração, remova `/tmp/backup-age.key` da VM (`shred -u /tmp/backup-age.key` ou `rm -f`).

Etapas executadas automaticamente por `restaurar-host.sh`:

1. valida `BACKUP_AGE_IDENTITY_FILE`, `manifest.json` e `image_tag` (SHA-1 completo de 40 caracteres hexadecimais) antes de derrubar a pilha;
2. executa `docker compose down --remove-orphans` (**nunca** `down -v`) e remove **apenas os 3 volumes de dados** (`app_postgres_data`, `qdrant_data`, `qdrant_snapshots`), preservando `caddy_data`, `caddy_config` e os volumes do Langfuse;
3. sobe `app-postgres` e `qdrant` vazios (`10-papeis.sh` recria os papéis);
4. executa `restaurar.sh` dentro do contêiner `backup` com `PGUSER`/`PGPASSWORD` do papel de migração (`APP_POSTGRES_MIGRATOR_*`), `QDRANT_API_KEY` e a chave privada montada `:ro` em `/run/secrets/backup-age.key`:
   - valida os SHA-256 de `app-postgres.dump.age` e de cada `qdrant/<colecao>.snapshot.age` declarados em `manifest.json`;
   - confere compatibilidade de versão do Qdrant (mesma minor ou minor seguinte);
   - decifra e restaura cada coleção via `POST /collections/{c}/snapshots/upload?priority=snapshot`;
   - decifra em streaming `age -d` diretamente para `pg_restore --no-owner --no-acl --exit-on-error --single-transaction`;
5. sobe a pilha completa na `IMAGE_TAG` registrada no `manifest.json` (`migrate` reaplica e valida `grants.sql`, depois sobem `api`, `worker`, `web` e `caddy`).

Após a restauração, confirme através do Caddy: login de um usuário existente, listagem de documentos prontos (`/api/documents`) e consulta à linhagem de um turno anterior (`/api/lineage/turns/{id}`).

### 7.5 RTO medido

> **Bloqueado nas provas da jornada T-035 (2026-12-02):**
> - **R1** (`evidencias/T-035/r1-jornada-pytest.txt`): interrompida no chat (E4) por HTTP `503` externo do Gemini.
> - **R2** (`evidencias/T-035/r2-jornada-pytest.txt`, commit `89bea71`): interrompida na ingestão do `worker` em ~5,5 s com `estado='falhou', motivo='erro_interno'` (corrigido em `6e8aede`).
> - **R3** (`evidencias/T-035/jornada-pytest.txt`, commit `393f536`): concluiu toda a jornada de aplicação pelo Caddy (HTTP→HTTPS, HSTS, cadastro, login com `__Host-training_session`, upload, ingestão até `pronto`, chat SSE incremental `E1`–`E12` + `final` `status='ok'` em `76.6855s`, e linhagem), mas foi interrompida na etapa 7 (`backup`) porque `infra/backup/backup.sh` (linha 77; mesma validação em `infra/backup/restaurar.sh`, linha 79) valida nomes de coleção do Qdrant com `^[A-Za-z0-9_-]+$` e recusou a coleção real criada pela aplicação (`ERRO: nome de coleção inválido no Qdrant: gemini-embedding-2@3072@fmt-v1`).
>
> Sem retry manual nem dublê, o RTO completo da jornada permanece sem valor cronometrado até que `backup.sh` e `restaurar.sh` aceitem `@` (e `.`, se aplicável) no nome das coleções do Qdrant e a restauração em pilha nova conclua fim a fim.

---

## 8. Rotação de segredos e chaves

### 8.1 Senhas dos papéis do Postgres (`APP_POSTGRES_APP_PASSWORD`, `APP_POSTGRES_MIGRATOR_PASSWORD`, `APP_POSTGRES_BACKUP_PASSWORD`)

1. Altere a senha do papel no Postgres conectado como `APP_POSTGRES_ADMIN_USER`:
   ```bash
   docker compose -f infra/compose.prod.yaml --env-file /etc/training-system/.env.production exec app-postgres \
     psql -U "$APP_POSTGRES_ADMIN_USER" -d postgres \
     -c "ALTER ROLE training_app PASSWORD '<nova_senha>';"
   ```
   (Para migração ou backup, substitua `training_app` pelo valor de `APP_POSTGRES_MIGRATOR_USER` ou `APP_POSTGRES_BACKUP_USER`.)
2. Atualize a variável correspondente em `/etc/training-system/.env.production`.
3. Recrie os serviços que usam a credencial rotacionada:
   ```bash
   # Para APP_POSTGRES_APP_PASSWORD:
   docker compose -f infra/compose.prod.yaml --env-file /etc/training-system/.env.production \
     up -d --force-recreate api worker
   ```
   (`migrate` lê `APP_POSTGRES_MIGRATOR_PASSWORD` e `backup` lê `APP_POSTGRES_BACKUP_PASSWORD` na execução seguinte; para validar imediatamente, rode `docker compose ... run --rm migrate` ou `backup-host.sh`.)

### 8.2 Chave do Qdrant (`QDRANT_API_KEY`) e chave `age` (`BACKUP_AGE_RECIPIENT`)

- **`QDRANT_API_KEY`**: gere novo valor com `openssl rand -hex 32`, atualize `/etc/training-system/.env.production` e recrie os serviços consumidores juntos (`up -d --force-recreate qdrant api worker`).
- **`BACKUP_AGE_RECIPIENT`**: gere um novo par `age-keygen` fora da VM e substitua apenas a chave pública (`age1...`) em `/etc/training-system/.env.production`. **Mantenha a chave privada anterior arquivada fora da VM** enquanto existirem backups antigos retidos que precisem ser decifrados.

### 8.3 Chaves de provedores de LLM (`GEMINI_API_KEY`, `OPENROUTER_API_KEY`)

1. Emita a nova chave no painel do provedor.
2. Atualize `/etc/training-system/.env.production`.
3. Recrie `api` e `worker`:
   ```bash
   docker compose -f infra/compose.prod.yaml --env-file /etc/training-system/.env.production \
     up -d --force-recreate api worker
   ```
4. Confirme ingestão/chat funcionando e só então revogue a chave antiga no provedor.

### 8.4 Segredos internos da API (`API_ATTEMPT_KEY_SECRET`, `API_CSRF_SECRET`)

1. Gere novo segredo com `openssl rand -hex 32` (garantindo que os dois continuem distintos e ≥ 32 bytes).
2. Atualize `/etc/training-system/.env.production` e recrie a `api`:
   ```bash
   docker compose -f infra/compose.prod.yaml --env-file /etc/training-system/.env.production \
     up -d --force-recreate api
   ```
3. **Efeito operacional**:
   - Rotacionar `API_CSRF_SECRET` invalida tokens CSRF derivados de sessões já abertas até que o navegador recupere o token via `GET /api/auth/csrf` ou faça novo login.
   - Rotacionar `API_ATTEMPT_KEY_SECRET` reinicia as chaves HMAC de contagem de tentativas de login/cadastro.

---

## 9. Reversão (rollback)

### 9.1 Sem migração de esquema na versão nova

1. Restaure `IMAGE_TAG` em `/etc/training-system/.env.production` para o SHA completo da versão anterior.
2. Reaplique a pilha:
   ```bash
   cd /opt/training-system
   docker compose -f infra/compose.prod.yaml --env-file /etc/training-system/.env.production up -d --wait
   ```

### 9.2 Com migração de esquema aplicada pela versão nova

Downgrades de migração podem recusar apagar dados; portanto, o procedimento padrão de reversão com mudança de esquema é restaurar o backup feito imediatamente antes da atualização:

```bash
cd /opt/training-system
CONFIRM_WIPE_VOLUMES=SIM \
BACKUP_AGE_IDENTITY_FILE=/tmp/backup-age.key \
/opt/training-system/infra/backup/restaurar-host.sh <backup_pre_atualizacao>
```

O script restaura Postgres e Qdrant e sobe automaticamente a pilha com a `IMAGE_TAG` registrada no `manifest.json` do backup.

---

## 10. Critério medido para sair da VM única (ADR-0019 §5)

A topologia de VM única permanece válida até que **ao menos um** dos limites abaixo seja observado em medição contínua de 7 dias em produção (gerando nova ADR antes de mudar a arquitetura):

- Memória de qualquer serviço acima de 85% do `mem_limit` no p95 (após um primeiro ajuste de limite) ou falta de memória livre para cache de páginas do Postgres;
- CPU média da VM acima de 70% por 30 minutos em horário de pico;
- Mais de 1% dos pedidos de turno de chat recusados com HTTP `503` por `API_CHAT_MAX_ACTIVE_GLOBAL` na maior VM disponível na região;
- Atraso típico de fila do `worker` acima de 1 minuto com CPU ociosa no máximo de `WORKER_CONCURRENCY` que cabe em memória;
- Requisito de disponibilidade com RTO menor que o tempo de restauração medido na seção 7.5;
- Volumes acima de 70% de ocupação sem possibilidade de expandir o disco da VM.
