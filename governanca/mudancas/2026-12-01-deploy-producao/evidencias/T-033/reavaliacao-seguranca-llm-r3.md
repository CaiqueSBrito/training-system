Revisor: subagente `security-reviewer` (papel `seguranca-llm`), somente leitura, HEAD 393f536, 2026-12-02.

# Reavaliação de segurança da T-033 (R3): pilha de produção

**Veredito: Falhou.** Todos os achados M1–M5 e B1–B10, B12 estão corrigidos. A R3 trouxe uma regressão de severidade média: o novo estágio `models` instala pacotes fora do `uv.lock` e sem a carência de 7 dias. Também achei duas falhas novas de severidade baixa.

Não li `.env`, não executei nada e não editei nada. Itens marcados [INFERENCE] não foram verificados.

## Achados novos

### Média

**N-M1. O estágio `models` não segue o lockfile nem a carência de 7 dias (regressão da R3)**
- **Onde:**
  - `apps/api/Dockerfile:12-15` roda `uv pip install "huggingface-hub==1.33.0"`.
  - `apps/worker/Dockerfile:13-19` roda `uv pip install ... --extra-index-url https://download.pytorch.org/whl/cpu --index-strategy unsafe-best-match "torch==2.15.0+cpu" "torchvision==0.29.2+cpu" "docling==2.150.1" "rapidocr==3.10.0"`.
- **Problema:**
  - Só os pacotes diretos têm versão fixa. Elas batem com o `uv.lock:622-623, 1231-1232, 2785-2786, 3265-3266`.
  - As dependências indiretas (dezenas no docling) são resolvidas na hora do build, sem hash e sem `exclude-newer`. O estágio não copia o `pyproject.toml`, então o `exclude-newer = "7 days"` (`pyproject.toml:8`) não vale ali.
  - `unsafe-best-match` mistura os índices PyPI e PyTorch para qualquer nome de pacote.
  - Isso contraria o ADR-0007 (`docs/adr/0007-monorepo-python-uv.md:10`) e o design §2.
- **Caminho de ataque:** uma versão maliciosa recém-publicada de uma dependência indireta (o caso do litellm citado no ADR-0006) roda código no build. Em seguida ela pode adulterar os arquivos de `/models/*`, que vão para o runtime em `apps/api/Dockerfile:51` e `apps/worker/Dockerfile:52-53`.
  - [INFERENCE] O impacto em execução se limita a pesos envenenados (safetensors e ONNX; `torch.load` usa `weights_only` por padrão desde o torch 2.6). O código malicioso no build continua sendo um risco real.
- **Correção:**
  - Gerar um `requirements-models.txt` com `uv pip compile --generate-hashes --exclude-newer <data>` (ou `uv export --frozen` a partir do lock) e instalar com `--require-hashes`.
  - Alternativa: definir `UV_EXCLUDE_NEWER` no estágio e trocar `unsafe-best-match` por um índice explícito só para torch e torchvision.
  - Com hashes, a confusão entre índices deixa de ser um risco.

### Baixa

| # | Arquivo:linha | Problema | Correção |
|---|---|---|---|
| N-B1 | `infra/backup/restaurar-host.sh:83` (com `:75-76`) | `-e "PGPASSWORD=${MIG_PASS}"` coloca a senha do papel de migração (dono do esquema) na linha de comando do `docker compose` no host. Ela fica visível em `ps` e em `/proc/*/cmdline` durante a restauração. É a mesma classe do problema corrigido no Redis (M2). | `export PGPASSWORD="${MIG_PASS}"` e passar só `-e PGPASSWORD` (sem valor), ou usar um env-file temporário com modo 0600. |
| N-B2 | `infra/backup/restaurar-host.sh:69` | `docker volume rm -f ... \|\| true` esconde a falha ao apagar os volumes (por exemplo, volume em uso). A restauração continua sobre dados antigos: o Qdrant é substituído em `restaurar.sh:103-112` e só depois o `pg_restore --exit-on-error` falha. O resultado é Qdrant e Postgres em estados diferentes. | Tirar o `\|\| true`, ou confirmar com `docker volume inspect` que os volumes sumiram antes do `up`. |

## Conferência de M1–M5, B1–B10 e B12

| Item | Status | Evidência (arquivo:linha) |
|---|---|---|
| M1 backup cifrado com age | Passou | `backup.sh:20-26` só aceita destinatário `age1*`. O snapshot fica em `/tmp` (tmpfs) e é cifrado em `:99-102`. O `pg_dump` vai direto para o `age` em `:120-121`, sem passar por texto claro em `/backup`. O manifesto guarda o SHA dos arquivos `.age` (`:113-116`, `:122-123`). A chave privada só entra na restauração (`restaurar-host.sh:20-24`, `:84-85`, montada `:ro`). |
| M1 restauração verificada | Passou | `pipefail` e `set -f` em `restaurar.sh:3-4`. Estrutura do manifesto conferida em `:52`. `verify_manifest_file` exige o hash de cada arquivo com `jq -er '.files[$k]'` e formato de 64 hex (`:54-71`). O dump é conferido em `:74` e cada coleção é validada com `^[A-Za-z0-9_-]+$` antes do hash (`:76-83`). O `backup.sh:77-80` também valida as coleções. A cópia fora da VM está documentada como etapa manual (`docs/operacao/deploy.md:265`). |
| B9 `IMAGE_TAG` | Passou | `restaurar-host.sh:37-47` valida `^[0-9a-f]{40}$` antes de derrubar a pilha. A exceção `t033-local-test` exige `ALLOW_LOCAL_TEST_IMAGE_TAG=1` definido pelo operador (`:40`). É um gancho de teste no script de produção, sem risco que se explore. |
| M2 segredos do Langfuse | Passou | Todos com `${...:?}` em `compose.langfuse.yaml:10-36, 40-57, 63, 71-72, 83-84`. Não sobrou `changeme` nem chave com zeros. |
| M2 senha do Redis | Passou | `compose.prod.yaml:454-468`: a senha vai para `/tmp/redis.conf` com modo 0600, dono `redis`, sem `--requirepass`. Sem o overlay, a subida falha em `:463`. |
| M3 `.dockerignore` | Passou | `.dockerignore:4-17` usa `**/.env`, `**/.env.*`, `**/.venv`, `**/__pycache__`, `**/*.pyc` e `**/node_modules`. Os `.dockerignore` das apps foram removidos. Os únicos ocultos em `apps/` são `.npmrc`, `.gitignore` e `.next/`, e o `.next/` está excluído. |
| M4 Node | Passou | `apps/web/Dockerfile:5, 45` usa `node:22.23.5-bookworm-slim` fixado por digest. [INFERENCE] A data de publicação (2026-11-24) vem do relatório R2, não conferi. |
| M5 logs | Passou | `x-logging` com driver `local`, 10m e 5 arquivos (`compose.prod.yaml:12-16`) em todos os serviços. `--no-access-log` em `:155`. O Caddyfile não tem diretiva `log`. |
| B1 OpenAPI | Passou | `Caddyfile:29-30` responde 404 em `/api/openapi.json`. O healthcheck interno continua funcionando (`compose.prod.yaml:210`). |
| B2 limites do Caddy | Passou | `Caddyfile:13` tem `idle 2m` e `:47-49` limita o corpo da web a 1MiB. `write 0` continua como risco aceito por causa do SSE. |
| B3 `ip_range` | Passou | `compose.prod.yaml:577-580`. O Caddy fica fixo em `.10`, fora do intervalo `.128/25`. |
| B4 rede edge interna | Passou | `edge` é `internal: true` (`:575`). A rede `public` é só do Caddy (`:345-348`). A web não tem `TRAINING_API_ORIGIN` (`:313-317`). |
| B5 `cap_drop` e `no-new-privileges` | Passou | Postgres com `cap_drop` ALL e só as capacidades mínimas (`:35-44`). Qdrant na imagem `-unprivileged` com `read_only` (`:72-84`). Backup com `read_only` e tmpfs (`:368-375`). Todos os serviços do Langfuse têm `cap_drop` ALL e `no-new-privileges`. |
| B6 chave do Qdrant | Passou | Obrigatória em `:89` e passada a api (`:178`), worker (`:241`) e backup (`:391`). O código usa a chave em `indexing.py:229`, `chat_runtime.py:35` e `isolation.py:175`. |
| B7 papel de backup e `pg_hba` | Passou | `10-papeis.sh:42-54` cria o papel de backup sem privilégios extras e com `pg_read_all_data`. O backup usa esse papel (`compose.prod.yaml:388-389`). O `pg_hba` recusa o superusuário por TCP (`10-papeis.sh:71-81`). O script roda depois do `pg_setup_hba_conf` da imagem. |
| B8 volumes | Passou | `restaurar-host.sh:67-70` usa `down` sem `-v` e apaga só os três volumes de dados (ver N-B2). |
| B10 pacotes do apk | Passou | `infra/backup/Dockerfile:9` fixa `curl=8.23.0-r0`, `jq=1.8.2-r0` e `age=1.3.2-r1`. |
| B12 CONNECT/TEMP | Passou | `10-papeis.sh:64-66` revoga `CONNECT` e `TEMPORARY` de `PUBLIC` em `postgres` e `template1`. |
| Estágio de modelos sem segredo | Passou (só quanto a segredos) | Não há `ARG`/`ENV` de token, o modelo é fixado por revisão de commit e o runtime fica offline. A procedência dos pacotes está em N-M1. |

## Observações (não são achados)

- Se alguém subir `--profile langfuse` sem o overlay, a ClickHouse pode subir com senha vazia. O Postgres e o Redis do Langfuse se recusam a subir. Ela só é alcançável pela rede interna `observability`, e o comando documentado sempre inclui o overlay.
- O `age` com chave pública não autentica quem gerou o backup. Para forjar um backup, o atacante precisa conhecer o destinatário, que fica no `.env` da VM. A cópia fora da VM sozinha não basta.
- Para operação, não para segurança:
  - o tmpfs do backup tem 256m (`compose.prod.yaml:370`) e pode ser pequeno para snapshots grandes. A falha é fechada.
  - a chave age montada precisa ser legível pelo uid 70.
- As revogações e o `pg_hba` só valem em volume novo, porque o `initdb.d` só roda na primeira subida.

## O que foi revisado

`infra/compose.prod.yaml`, `infra/compose.langfuse.yaml`, `infra/Caddyfile`, `infra/backup/{backup.sh,restaurar.sh,backup-host.sh,restaurar-host.sh,Dockerfile,systemd/training-backup.service}`, `infra/postgres/initdb/10-papeis.sh`, `infra/migrate/migrar.py` (trechos), `apps/{api,worker,web}/Dockerfile`, `.dockerignore`, `.env.production.example`, `uv.lock` e `pyproject.toml` (carência e versões), e o ADR-0007. Também li os trechos que usam a chave do Qdrant, `TRAINING_API_ORIGIN` e `openapi_url`, e os relatórios R2 e R3 e a revisão anterior.