Revisor: subagente `security-reviewer` (papel `seguranca-llm`), somente leitura, commit c1442d7, 2026-12-02.

# Revisão de segurança da T-033 (commit c1442d7): pilha de produção

## Veredito: **Falhou**

Não encontrei nenhum achado crítico ou alto. O veredito é Falhou por causa de cinco achados de severidade média. Três deles contrariam regras do próprio projeto: o DEP-SEG-001 manda que segredo sem valor faça a subida falhar, e o design §2 e §9 pedem pacotes com versão fixada e backup cifrado. Todos têm correção pequena.

## Achados

### Média

**M1. O backup fica sem cifra e a conferência de integridade na restauração pode ser contornada**
- **Arquivos:**
  - `infra/backup/backup.sh:66` grava `pg_dump -Fc` em texto claro na mesma VM. O dump guarda contas, hashes de senha, documentos e chat, que são dados pessoais pela LGPD.
  - `infra/backup/restaurar.sh:25-38`: se `jq` falha, a leitura em `while` recebe entrada vazia. Sem `pipefail`, a conferência passa. Isso acontece, por exemplo, com um `manifest.json` válido sem `.files`.
  - `restaurar.sh:55-60` e `:64-70`: os arquivos restaurados (`qdrant/${col}.snapshot` e `app-postgres.dump`) não precisam constar em `.files`. Ou seja, o SHA não fica amarrado ao que é restaurado.
  - O `col` vindo do manifesto não é validado. Ele vai para a URL do Qdrant e para o caminho do arquivo, com `../`, e passa sem aspas pelo `for`, sujeito a glob.
  - O SHA protege contra corrupção, não contra adulteração. Quem altera uma cópia fora da VM leva SQL arbitrário ao banco como dono do esquema.
  - A cópia fora da VM cifrada do design §9 não existe em nenhum script.
- **Correção:**
  - Cifrar com autenticação no próprio `backup.sh`, por exemplo `age`/`gpg` com chave pública. O `restaurar.sh` decifra e verifica antes de qualquer uso. Ferramenta nova precisa de aprovação humana (regra 5).
  - No `restaurar.sh`: usar `set -o pipefail`; procurar o hash de cada arquivo a restaurar com `jq -e --arg k ... '.files[$k]'` e falhar se faltar; validar `col` com `^[A-Za-z0-9_-]+$`; aplicar `set -f`.

**M2. Segredos do perfil Langfuse têm valores padrão conhecidos**
- **Arquivos:** `infra/compose.prod.yaml:24-52, 405, 428, 447, 451, 476, 512`. São `:-changeme` e `ENCRYPTION_KEY` com 64 zeros. Isso contraria o DEP-SEG-001 (`${VAR:?}`).
- **Risco:** ligar o perfil sem preencher o `.env` sobe NextAuth, MinIO, Redis e ClickHouse com segredos públicos. O ADR-0019 §4 prevê acesso por túnel SSH, e qualquer exposição futura dá sessão forjável.
- **Correção:** trocar para `${LANGFUSE_...:?Defina ...}`. Além disso, `--requirepass` em `:450-451` deixa a senha visível em `ps` e `docker inspect`. Melhor passar por arquivo de configuração.

**M3. As regras do `.dockerignore` só valem na raiz**
- **Arquivos:** `.dockerignore:3-4, 8, 12-15, 16`. As regras `.env`, `.env.*`, `.venv`, `__pycache__`, `*.pyc` e `node_modules` sem `**/` só pegam a raiz do contexto.
- **Problema concreto:**
  - `apps/web/node_modules` existe na máquina local.
  - Em `apps/web/Dockerfile:42`, o `COPY apps/web ./` vem depois do `npm ci` (`:40`) e sobrescreve a árvore limpa com o `node_modules` do host. A integridade do lockfile se perde em todo build local, inclusive na prova da T-035, que usa os `build:` do compose.
  - Um `apps/*/.env*` futuro também entraria no contexto. Hoje não existe nenhum.
  - Os arquivos `apps/{api,worker,web}/.dockerignore` são ignorados, porque o contexto é a raiz.
- **Correção:** prefixar com `**/` (`**/.env`, `**/.env.*`, `!**/.env*.example`, `**/node_modules`, `**/.venv`, `**/__pycache__`, `**/*.pyc`) e apagar os `.dockerignore` sem efeito.

**M4. O Node do runtime web está desatualizado**
- **Arquivo:** `apps/web/Dockerfile:5` e `:45`, com `node:22.15.0`, de abril de 2025.
- **Risco:** a 22.15.1 corrigiu a CVE-2025-23166 (alta: queda do processo por erro em operação criptográfica assíncrona). [INFERENCE] Também houve releases de segurança posteriores da linha 22. O digest fixa a versão, mas a versão tem falhas conhecidas.
- **Correção:** subir para a 22.x mais recente com 7 dias ou mais (ADR-0007), ou para a LTS ativa, por digest.

**M5. Logs sem rotação e access log com o IP do cliente**
- **Arquivo:** `infra/compose.prod.yaml:140-158`. O Uvicorn roda sem `--no-access-log`. Com `--proxy-headers`, ele grava o IP real do cliente (dado pessoal) e o caminho em cada requisição.
- **Problema:** nenhum serviço tem `logging:` (busquei `max-size`, `log-opts` e `logging:`, sem resultado). O driver json-file cresce sem limite, o que pode encher o disco, e guarda os IPs sem prazo.
- **Correção:** um `x-logging` com `driver: local` (ou json-file) com `max-size: 10m` e `max-file: "5"` em todos os serviços. Também `--no-access-log`, ou uma retenção definida no runbook.

### Baixa

| # | Arquivo:linha | Problema | Correção |
|---|---|---|---|
| B1 | `apps/api/src/training_api/app.py:77-79`, `infra/Caddyfile:28` | `openapi_url` continua ativo com docs desligadas, então `/api/openapi.json` é público e mostra o esquema inteiro (decisão do ADR-0019, mas é exposição). | No Caddy, dentro do `handle_path`: `@oa path /openapi.json` com `respond @oa 404`. O healthcheck interno continua funcionando. |
| B2 | `infra/Caddyfile:12-13, 43-45` | `write 0` vale para todo o site, inclusive a web. Um cliente que lê devagar segura conexões sem limite. `idle 5m` é longo, e `handle` da web não tem `request_body max_size`. | Na web: `request_body { max_size 1MiB }`. Baixar `idle` para 2m. O risco que sobra de leitura lenta no SSE fica registrado; o prazo do turno de 180 s limita a API. |
| B3 | `infra/compose.prod.yaml:339, 524-526` | O IP fixo do Caddy (`.10`) cai dentro do intervalo dinâmico. `web`/`api` sobem antes e podem pegá-lo. Aí o Caddy não sobe, e o contêiner errado vira proxy confiável do `--forwarded-allow-ips`. | Acrescentar `ip_range: 172.30.10.128/25` no `ipam.config`. |
| B4 | `compose.prod.yaml:298-307, 522-526` | `edge` não é `internal`, então a `web` tem saída para a internet. Ela também alcança `api:8000` direto, com `TRAINING_API_ORIGIN` setado, e o `/api/[...path]` do Next funciona como caminho alternativo que a API vê como vindo do IP da web. | `edge` com `internal: true` e uma rede `public` só para o Caddy (portas e ACME). Tirar `TRAINING_API_ORIGIN` da web em produção. |
| B5 | `compose.prod.yaml:55-104, 322-358, 360-389`, perfil langfuse | `app-postgres`, `qdrant`, `backup` e langfuse não têm `cap_drop`/`no-new-privileges`. O Caddy e o Qdrant rodam como root, e Caddy e `backup` não têm `read_only`. | Postgres: `cap_drop: ALL` + `cap_add: [CHOWN, DAC_OVERRIDE, FOWNER, SETGID, SETUID]` + `no-new-privileges`. Qdrant: imagem `-unprivileged` ou `user:`. `backup`: `read_only` + tmpfs. |
| B6 | `compose.prod.yaml:83-104` | O Qdrant não tem API key. Todo contêiner da `backend` (inclusive o worker, que lê documentos não confiáveis) lê, apaga e gera snapshots. | `QDRANT__SERVICE__API_KEY` obrigatório, passado à api, ao worker e ao backup. |
| B7 | `compose.prod.yaml:384-385` | O backup usa o papel de migração (dono, com DDL) para ler, quando só precisa de leitura. O superusuário entra por TCP a partir de qualquer contêiner da `backend` (pg_hba padrão). | Papel `training_backup` com `pg_read_all_data` para o dump (a restauração continua com o de migração). Um `pg_hba` que recuse o superusuário fora do socket local. |
| B8 | `infra/backup/restaurar-host.sh:31` | `down -v --remove-orphans` apaga todos os volumes, inclusive `caddy_data` (conta e certificados ACME, com risco de bater no limite do Let's Encrypt) e os do Langfuse. O design §9.1 só prevê apagar os de Postgres/Qdrant. | `down` sem `-v`, depois `docker volume rm` só dos três volumes de dados. |
| B9 | `restaurar-host.sh:35-37` | `IMAGE_TAG` vem do manifesto (que não é autenticado) e pode escolher qualquer etiqueta antiga do GHCR. | Validar `^[0-9a-f]{40}$`. |
| B10 | `infra/backup/Dockerfile:5` | `apk add curl jq` não fixa versão, e o design §2 pede versão fixada. | `curl=<versão> jq=<versão>`. |
| B11 | `apps/web/next.config.ts:7` | CSP em produção com `script-src 'unsafe-inline'`, o que enfraquece a proteção contra XSS. | Nonce via proxy/middleware do Next numa mudança do papel frontend. |
| B12 | `infra/postgres/initdb/10-papeis.sh:47-49` | Só o banco da aplicação revoga `CONNECT`/`TEMP` de `PUBLIC`. O papel de execução entra em `postgres`/`template1` e cria tabela temporária lá. | `REVOKE CONNECT, TEMPORARY ON DATABASE postgres, template1 FROM PUBLIC`. |

## Itens conferidos sem achado (Passou)

- **Segredos em imagens:** nenhum `ARG`/`ENV` com segredo, e o `.env` da raiz fica fora do contexto. O estágio final leva só o venv, os pesos e os arquivos necessários; npm, npx e corepack são removidos da web.
- **Usuário das imagens próprias:** api e worker rodam como `10001` sem shell de login, web como `node`, backup como `70`.
- **Endurecimento de api, worker, web e migrate:** `read_only`, `cap_drop ALL` e `no-new-privileges`. O Caddy só tem `NET_BIND_SERVICE`.
- **Portas publicadas:** só o Caddy publica a 80 e a 443. `backend` e `observability` são `internal`. Postgres, Qdrant e Langfuse não têm porta nem rota para fora.
- **TLS:** ACME e redirecionamento automático para HTTPS, HTTP/3 desligado, HSTS (sem `includeSubDomains`, por decisão registrada), `nosniff`, `-Server`. A CSP, o `X-Frame-Options: DENY`, `frame-ancestors 'none'` e o `Referrer-Policy` vêm do Next.
- **SSE e timeouts:** `/api` com `flush_interval -1`, sem `encode`, timeouts de 300 s, corpo limitado a 21MiB, `read_header 10s` contra conexão lenta.
- **Cabeçalhos de proxy:** o Caddy não tem `trusted_proxies`, então sobrescreve o `X-Forwarded-For` recebido. O Uvicorn confia só em `172.30.10.10` (com a ressalva B3).
- **Papéis no Postgres:** os três papéis estão separados. Migração e execução são `NOSUPERUSER`; o de execução é `NOINHERIT`, não é dono de nada e não tem `CREATE`/`TEMP`/`TRUNCATE`/`TRIGGER`. O `migrar.py` confere tudo isso a cada subida, aplica os grants com `sql.Identifier`, e o `10-papeis.sh` usa `%I`/`%L` com variáveis do psql. Nenhuma injeção.
- **Restauração:** nenhuma injeção de comando. Não há `eval`, as variáveis vão entre aspas para curl e pg_restore, e o `basename` no host corta a travessia de diretório. O `pg_restore` roda com `--no-owner --no-acl --single-transaction`.
- **Imagens base:** todas fixadas por tag e digest (Python, Node, uv, Postgres, Qdrant, Caddy, Langfuse, MinIO), menos os pacotes apt/apk (B10).
- **Logs:** o Caddy não tem diretiva `log`, então não grava access log. Os scripts não ecoam credenciais, e o `migrate` usa `hide_parameters`. Ressalva no M5.

## O que foi revisado

- `apps/{api,worker,web}/Dockerfile`, `.dockerignore` (raiz e apps), `infra/compose.prod.yaml` (inteiro), `infra/Caddyfile`, `infra/migrate/migrar.py`, `infra/postgres/{grants.sql,initdb/10-papeis.sh}`, `infra/backup/{Dockerfile,backup.sh,restaurar.sh,backup-host.sh,restaurar-host.sh,systemd/training-backup.service}`, `.env.production.example`, ADR-0019, ADR-0020 e o `design.md`.
- Para confirmar comportamento, li também `apps/web/next.config.ts`, `apps/web/.npmrc`, `apps/web/src/app/api/[...path]/route.ts` (trecho), `apps/api/src/training_api/{app.py,limits.py}` (trechos).
- Não li nenhum `.env`, não executei nada e não editei nada.