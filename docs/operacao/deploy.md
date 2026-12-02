# Runbook de deploy e operação — Training System

Este documento é o runbook operacional da pilha de produção do Training System (requisito `DEP-RUN-001`, [ADR-0019](../adr/0019-topologia-producao.md) e [ADR-0020](../adr/0020-papeis-banco.md)).

> **Estado (Fase 1 / G3 da T-035):** esqueleto estrutural com os comandos e caminhos reais da pilha de produção (`infra/compose.prod.yaml`, `infra/Caddyfile`, `infra/backup/`). As medições empíricas da prova local (pico de memória por serviço e RTO da restauração) serão preenchidas na Fase 2 da T-035 após a aprovação dos casos de verificação.

---

## 1. Pré-requisitos e provisionamento da VM

- **Arquitetura e localização**: 1 VM Linux **x86-64** em região no **Brasil (São Paulo)**, mantendo contas, documentos e linhagem em território nacional (LGPD, ADR-0019 §1). O código e as imagens são neutros de provedor.
- **Dimensionamento mínimo**:
  - Sem perfil `langfuse`: **8 vCPU, 16 GiB de RAM, 100 GiB de SSD**.
  - Com perfil `langfuse` ligado: **32 GiB de RAM** (ClickHouse, Redis, MinIO e Postgres do Langfuse).
- **Software no host**:
  - Docker Engine com plugin Docker Compose v2 (`docker compose version`).
  - `openssl` para geração local de segredos.
  - `systemd` para agendamento do backup diário.
  - Nada da aplicação Python/Node é instalado diretamente no host.
- **Rede e firewall**:
  - Liberar entrada pública apenas em **80/tcp** (redirecionamento HTTP → HTTPS) e **443/tcp** (HTTPS pelo Caddy), além de SSH restrito para administração.
  - Postgres (`5432`), Qdrant (`6333`) e Langfuse não publicam porta no host.
- **Diretórios no host**:
  - Código/manifestos de operação em `/opt/training-system`.
  - Arquivo de ambiente fora do repositório em `/etc/training-system/.env.production` (modo `0600`).
  - Diretório de backups em `/var/backups/training-system` (dono `70:70`, modo `0700`).

---

## 2. Conformidade LGPD e cláusulas-padrão da ANPD (ação obrigatória do humano)

> **Responsabilidade exclusiva do controlador humano (fora de automação):** antes de abrir o ambiente de produção a usuários reais, o controlador deve formalizar a base legal e os instrumentos de transferência internacional de dados exigidos pela **Resolução CD/ANPD nº 19/2024**.

- **Dados armazenados no Brasil**: contas (`app_user`), documentos enviados, chunks, índices no Qdrant e linhagem de chat permanecem na VM em região brasileira.
- **Transferência internacional via provedores de LLM**: chamadas às APIs do **Google (Gemini)** e do **OpenRouter** enviam trechos de documentos e mensagens para processamento fora do país. A adoção das cláusulas-padrão da ANPD (ou mecanismo equivalente válido) com esses provedores é responsabilidade contratual do controlador humano.
- **Backups**: os dumps do Postgres e snapshots do Qdrant contêm dados pessoais. A cópia fora da VM deve ser cifrada e armazenada em destino escolhido e contratado pelo humano.

---

## 3. Segredos e variáveis de ambiente (sem valores)

O modelo versionado sem valores está em `.env.production.example`. Nenhum segredo real pode ser versionado no repositório nem embutido em imagens.

1. Crie o arquivo fora do repositório e restrinja as permissões:
   ```bash
   sudo install -d -m 0700 /etc/training-system
   sudo cp .env.production.example /etc/training-system/.env.production
   sudo chmod 0600 /etc/training-system/.env.production
   ```
2. Gere segredos aleatórios independentes (mínimo de 32 bytes) para a API e senhas distintas para os três papéis do Postgres (ADR-0020):
   ```bash
   openssl rand -hex 32
   ```
   - `API_ATTEMPT_KEY_SECRET` e `API_CSRF_SECRET` devem ser **distintos** e ter pelo menos 32 bytes.
   - `APP_POSTGRES_ADMIN_PASSWORD`, `APP_POSTGRES_MIGRATOR_PASSWORD` e `APP_POSTGRES_APP_PASSWORD` devem ser distintos entre si.
   - `API_COOKIE_SECURE=true` e `API_DOCS_ENABLED=false` são obrigatórios em produção (a API recusa subir em produção com cookie inseguro).
   - Preencha `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `SITE_ADDRESS`, `ACME_EMAIL` e `IMAGE_TAG` (SHA completo do commit publicado no GHCR).
   - Em produção com domínio público, deixe `CADDY_TLS=` vazio (ACME automático). Na prova local sem domínio público, use `SITE_ADDRESS=localhost` e `CADDY_TLS=internal`.
3. Variáveis opcionais do perfil `langfuse` (`LANGFUSE_*`) só são necessárias se `--profile langfuse` for usado (VM ≥ 32 GiB).

---

## 4. Primeira subida e verificação de saúde

1. Prepare o diretório de backup com o dono do contêiner `backup` (`70:70`):
   ```bash
   sudo install -d -o 70 -g 70 -m 0700 /var/backups/training-system
   ```
2. Suba a pilha de produção aguardando todos os healthchecks e a conclusão do `migrate`:
   ```bash
   docker compose -f infra/compose.prod.yaml --env-file /etc/training-system/.env.production up -d --wait
   ```
   Ordem garantida pelo Compose (`DEP-TOP-001`):
   1. `app-postgres` e `qdrant` saudáveis;
   2. `migrate` executa `python /app/infra/migrate/migrar.py` e termina com código `0`;
   3. `api` e `worker` iniciam somente após `migrate` concluir com sucesso;
   4. `web` inicia após `api` saudável;
   5. `caddy` inicia após `api` e `web` saudáveis.
3. Confira o estado dos serviços:
   ```bash
   docker compose -f infra/compose.prod.yaml --env-file /etc/training-system/.env.production ps
   ```
4. **Prova local sem domínio público**: use `SITE_ADDRESS=localhost` e `CADDY_TLS=internal`, extraia a CA interna do Caddy (`/data/caddy/pki/authorities/local/root.crt`) para o cliente/navegador da prova e valide cadastro, login com cookie `__Host-training_session`, envio de documento, ingestão pelo worker, chat SSE incremental e consulta à linhagem através do Caddy.

### Medição de memória na prova local

> [A preencher na Fase 2 da T-035: tabela com pico de memória por serviço medido via `docker stats` durante a jornada completa e comparação com os limites do `infra/compose.prod.yaml`.]

---

## 5. Migração de banco de dados

- As migrações são aplicadas exclusivamente pelo serviço único `migrate` (`python /app/infra/migrate/migrar.py`), conectado com o papel `APP_POSTGRES_MIGRATOR_USER` (dono do banco e do esquema `public`, sem superusuário).
- O `migrate` executa, em ordem:
  1. `training_lineage.migrate(engine, 'head')` (Alembic);
  2. aplicação transacional de `infra/postgres/grants.sql` para `APP_POSTGRES_APP_USER`;
  3. verificação da matriz de privilégios (nenhum objeto pertencente ao papel de execução, sem `TRUNCATE`/`TRIGGER`/`REFERENCES`, sem `EXECUTE` fora da lista da ADR-0020).
- Se qualquer etapa falhar, o `migrate` sai com código ≠ 0 e `api`/`worker` não sobem.
- **Migração de banco pré-existente** (vindo de papel único de desenvolvimento para o modelo de três papéis da ADR-0020): execute `REASSIGN OWNED BY <papel_antigo> TO training_migrator` como administrador e rode o serviço `migrate`.

---

## 6. Atualização sem perda

1. Execute um backup antes de alterar a versão:
   ```bash
   /opt/training-system/infra/backup/backup-host.sh
   ```
2. Atualize `IMAGE_TAG` em `/etc/training-system/.env.production` para o novo SHA completo do commit publicado no GHCR.
3. Baixe as novas imagens e reaplique a pilha:
   ```bash
   docker compose -f infra/compose.prod.yaml --env-file /etc/training-system/.env.production pull
   docker compose -f infra/compose.prod.yaml --env-file /etc/training-system/.env.production up -d --wait
   ```
   O serviço `migrate` roda novamente (no-op se o esquema já estiver em `head`) antes de recriar `api` e `worker`.

---

## 7. Backup e restauração

### Backup diário automatizado

- O script de host `infra/backup/backup-host.sh`:
  1. para apenas o `worker` (`docker compose stop worker`, aguardando o job corrente);
  2. executa `docker compose --profile ops run --rm backup` (`backup.sh` tira snapshot das coleções do Qdrant primeiro, faz `pg_dump -Fc` do Postgres depois, grava `manifest.json` com SHA-256 e aplica retenção `BACKUP_KEEP_DAILY`/`BACKUP_KEEP_WEEKLY`);
  3. religa o `worker` num `trap`, mesmo em caso de falha.
- **Espaço em disco**: durante o backup, cada coleção do Qdrant ocupa espaço simultaneamente no volume `qdrant_snapshots` e em `/var/backups/training-system` até a remoção do snapshot no servidor. Confira o espaço livre (`df -h`) antes de backups manuais.
- **Agendamento no host (`systemd`)**: instale as unidades versionadas em `infra/backup/systemd/training-backup.service` e `infra/backup/systemd/training-backup.timer` em `/etc/systemd/system/`, recarregue o daemon e habilite o timer:
  ```bash
  sudo cp infra/backup/systemd/training-backup.service infra/backup/systemd/training-backup.timer /etc/systemd/system/
  sudo systemctl daemon-reload
  sudo systemctl enable --now training-backup.timer
  ```
- **Cópia fora da VM**: copie periodicamente `/var/backups/training-system` de forma cifrada para armazenamento externo definido pelo controlador humano.

### Restauração em pilha nova ou volumes limpos

O script `infra/backup/restaurar-host.sh` exige confirmação explícita (`CONFIRM_WIPE_VOLUMES=SIM`), derruba a pilha atual com remoção de volumes, sobe `app-postgres` e `qdrant` vazios, executa `restaurar.sh` (valida SHA-256 do manifesto, verifica compatibilidade de versão do Qdrant, restaura coleções e aplica `pg_restore --no-owner --no-acl --exit-on-error --single-transaction`) e sobe a pilha na `IMAGE_TAG` registrada no manifesto:

```bash
CONFIRM_WIPE_VOLUMES=SIM /opt/training-system/infra/backup/restaurar-host.sh <AAAAMMDDTHHMMSSZ>
```

Após a subida, valide o login de um usuário, a listagem de documentos prontos e a consulta à linhagem de um turno anterior.

### RTO medido

> [A preencher na Fase 2 da T-035: tempo cronometrado de restauração (RTO) no ensaio em pilha nova.]

---

## 8. Rotação de segredos e chaves

1. **Senhas dos papéis do Postgres (`APP_POSTGRES_MIGRATOR_PASSWORD`, `APP_POSTGRES_APP_PASSWORD`)**:
   - Atualize a senha no banco como administrador (`APP_POSTGRES_ADMIN_USER`) via `docker compose exec`:
     ```bash
     docker compose -f infra/compose.prod.yaml --env-file /etc/training-system/.env.production exec app-postgres \
       psql -U "$APP_POSTGRES_ADMIN_USER" -d postgres -c "ALTER ROLE training_app PASSWORD '<nova_senha>';"
     ```
   - Atualize a variável correspondente em `/etc/training-system/.env.production`.
   - Recrie os serviços afetados (`api` e `worker` para `training_app`; `migrate` e `backup` usam `training_migrator` na próxima execução):
     ```bash
     docker compose -f infra/compose.prod.yaml --env-file /etc/training-system/.env.production up -d --force-recreate api worker
     ```
2. **Chaves de provedores de LLM (`GEMINI_API_KEY`, `OPENROUTER_API_KEY`)**:
   - Gere a nova chave no painel do provedor, atualize `/etc/training-system/.env.production`, recrie `api` e `worker` (`up -d --force-recreate api worker`) e revogue a chave antiga após confirmar o funcionamento.
3. **Segredos da API (`API_ATTEMPT_KEY_SECRET`, `API_CSRF_SECRET`)**:
   - Gere novo valor com `openssl rand -hex 32` (mantendo os dois distintos), atualize `/etc/training-system/.env.production` e recrie `api`.
   - **Impacto**: rotacionar `API_CSRF_SECRET` invalida tokens CSRF derivados de sessões abertas até que o navegador recupere o token ou faça novo login; rotacionar `API_ATTEMPT_KEY_SECRET` reinicia os contadores de limite de tentativas de login/cadastro.

---

## 9. Reversão (rollback)

1. **Sem alteração de esquema de banco na versão nova**:
   - Restaure `IMAGE_TAG` em `/etc/training-system/.env.production` para o SHA completo da versão anterior.
   - Reaplique a pilha:
     ```bash
     docker compose -f infra/compose.prod.yaml --env-file /etc/training-system/.env.production up -d --wait
     ```
2. **Com migração de banco aplicada pela versão nova**:
   - Como downgrades de migração podem recusar perda de dados, o caminho padrão de reversão é restaurar o backup tirado imediatamente antes da atualização:
     ```bash
     CONFIRM_WIPE_VOLUMES=SIM /opt/training-system/infra/backup/restaurar-host.sh <backup_pre_atualizacao>
     ```
   - O script sobe automaticamente a pilha com a `IMAGE_TAG` registrada no `manifest.json` do backup.
