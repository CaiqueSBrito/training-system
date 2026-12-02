# Relatório R2 — T-033 (achados OpenAI R1–R5, segurança M1–M5 / B1–B10 / B12 e PyTorch CPU)

Data: 2026-12-02  
Base de código: commit `6fb4910` (inclui `QDRANT_API_KEY` nas apps e retry da T-039).  
Comando da prova final única: `uv run pytest infra/tests -v -m "not jornada_prod"` (`evidencias/T-033/pytest-r2.txt`, 780,26 s).  
Resultado geral: **Falhou** — **52 passaram, 3 falharam, 1 desmarcado** (todas as 3 falhas são defeitos triviais de script nos testes, zero defeito de produto; preservadas sem retry).

## Novas imagens locais (para uso da T-035)

| Imagem | Tag | Digest SHA-256 | Tamanho |
| --- | --- | --- | --- |
| `ghcr.io/caiquesbrito/training-system/api` | `t033-local-test` | `sha256:dbd8e5e73953f759cecac1da7f31a0fd3674b26397cc31e85a710531e3b51720` | 6,95 GB (antes 14,4 GB) |
| `ghcr.io/caiquesbrito/training-system/worker` | `t033-local-test` | `sha256:a330cf6ebca34391620752f87d981e40043d8b2d12bbdb732aa2f628795d02f5` | 4,58 GB (antes 12,1 GB) |
| `ghcr.io/caiquesbrito/training-system/web` | `t033-local-test` | `sha256:39e683e3cad952776e008d42e783cd8084bf27be40aac8faffe15b4f400ff844` | 422 MB |
| `ghcr.io/caiquesbrito/training-system/backup` | `t033-local-test` | `sha256:c0739354c2e5238e723bcb2c2d80be8bbc512b500f422de5ea51e9df1d9c2981` | 451 MB |

Detalhes da migração PyTorch CPU em `evidencias/T-033/torch-cpu.md`.

## Status por requisito e achado R2

| Item | Status na prova `pytest-r2.txt` | Evidência |
| --- | --- | --- |
| `DEP-IMG-001` (incl. M3, M4, PyTorch CPU) | `Passou` | 8/8 em `test_dep_img_imagens.py` (incl. reranker offline CPU) + `test_m3_m4_m5_b1_b2_b3_b4_b5_b6_b7_b12_endurecimento_estatico`. Node `22.23.5-bookworm-slim` (`2026-11-24`, >= 8d). `.dockerignore` recursivo `**/`, `.dockerignore` por app removidos. |
| `DEP-TOP-001` (incl. M5, B3, B4, B5, R4) | `Passou` | 7/7 em `test_dep_top_compose.py` + `test_r4_overlay_langfuse_conecta_api_e_worker_e_base_segue_isolada` + `test_m3_m4_m5_b1_b2_b3_b4_b5_b6_b7_b12_endurecimento_estatico`. `x-logging` 10m/5 em todos os serviços, `--no-access-log`, `edge internal` + `ip_range 172.30.10.128/25` + rede `public` só no Caddy, `web` sem `TRAINING_API_ORIGIN`, `qdrant:v1.20.2-unprivileged` + `read_only`, `cap_drop ALL` + `no-new-privileges` em todos os serviços. |
| `DEP-PRX-001` (incl. B1, B2) | `Passou` | 2/2 em `test_dep_prx_caddy.py` (`/api/openapi.json` → `404`, `/api/probe` → `200`, HTTP→HTTPS, HSTS, SSE incremental sem buffer) + `max_size 1MiB` na web e `idle 2m`. |
| `DEP-BD-001` (incl. B7, B12 estático) | `Passou` | 2/2 em `test_dep_bd_papeis.py`; papel `training_backup` (`pg_read_all_data`), `pg_hba.conf` recusando superusuário via TCP e `REVOKE CONNECT, TEMPORARY ON DATABASE postgres, template1 FROM PUBLIC` em `10-papeis.sh`. Sonda viva B6/B7/B12 falhou apenas por `SyntaxError` no script inline do teste novo (ver F3). |
| `DEP-SEG-001` (incl. R2, M2) | `Passou` | 13/13 em `test_dep_seg_env.py` (incl. `APP_POSTGRES_BACKUP_PASSWORD` e `QDRANT_API_KEY`) + `test_r2_m2_langfuse_sem_segredos_padrao_e_redis_sem_senha_em_cli` (todos segredos Langfuse com `${VAR:?}`, zero `changeme`/zeros, Redis via `/tmp/redis.conf`). |
| `DEP-BKP-001` (R1, R5/B10, M1 negativos) | `Passou` (parcial) / `Falhou` (auditoria F1 e R3/B8 F2) | R1 retenção semanal (4 domingos preservados no Alpine) **Passou**; R5/B10 (`curl=8.23.0-r0`, `jq=1.8.2-r0`, `age=1.3.2-r1`, todos >= 38d no APKINDEX) **Passou**; M1 negativos (manifesto sem `.files` e coleção `../escape`) **Passou**; backup cifrado real com `age` executou com exit 0, mas auditoria do teste falhou por SIGPIPE 141 (F1) e teste estático de `restaurar-host.sh` casou texto no comentário (F2). |
| T-034 CI e T-035 runbook (fora de T-033) | `Passou` | `test_dep_ci_workflow.py` 11/11 **Passou**; `test_dep_jornada_prod.py` 2/2 **Passou** (`jornada_prod` desmarcado). |

## Causas exatas das 3 falhas preservadas (todas defeitos de teste, zero defeito de produto)

1. **F1 — `infra/tests/test_dep_bkp_backup.py:246` (`exit 141` = SIGPIPE)**:
   - O `backup.sh` real concluiu com sucesso (`exit 0`), cifrando `app-postgres.dump.age` e `qdrant/*.snapshot.age` com `age`.
   - Na etapa de auditoria do teste (`audit_backup_sh`), `set -euo pipefail` + `age -d -i "$keyfile" "$d/app-postgres.dump.age" | head -c 5 | grep -q '^PGDMP$'` fechou o pipe após 5 bytes, enviando `SIGPIPE` (`141`) ao `age -d`, que o `pipefail` reportou como erro.
   - **Correção**: decifrar `app-postgres.dump.age` para arquivo temporário em `/tmp` dentro da auditoria e então ler os 5 primeiros bytes do arquivo (sem pipe cortado sob `pipefail`). Exige autorização para editar 1 linha no caso congelado `test_dep_bkp_backup.py`.
2. **F2 — `infra/tests/test_dep_r2_hardening.py:282` (`assert 'down -v' not in script_txt`)**:
   - `restaurar-host.sh` **não** executa `down -v` (executa `compose down --remove-orphans` e remove só os 3 volumes `app_postgres_data`, `qdrant_data`, `qdrant_snapshots`); o `assert` casou o comentário `# R3/B8: NUNCA usar \`down -v\``.
   - **Correção**: ignorar linhas de comentário (`#`) na verificação de `test_dep_r2_hardening.py` (arquivo novo, fora de `casos_aprovados`).
3. **F3 — `infra/tests/test_dep_r2_hardening.py:379` (`SyntaxError: invalid syntax`)**:
   - Na string inline `probe_py`, faltou `\n` entre `import os, urllib.request, urllib.error, psycopg;` e `try:`.
   - **Correção**: trocar `;` por `\n` em `test_dep_r2_hardening.py` (arquivo novo, fora de `casos_aprovados`).

## Interface clara para o runbook da T-035 (cópia fora da VM e variáveis R2)

- **Variáveis novas obrigatórias em `/etc/training-system/.env.production`** (ver `.env.production.example`):
  - `APP_POSTGRES_BACKUP_USER=training_backup` e `APP_POSTGRES_BACKUP_PASSWORD` (papel somente leitura com `pg_read_all_data`, usado pelo serviço `backup`).
  - `QDRANT_API_KEY` (obrigatória em `qdrant`, `api`, `worker`, `backup`).
  - `BACKUP_AGE_RECIPIENT` (chave pública `age1...`; a chave privada `AGE-SECRET-KEY-1...` **nunca** fica na VM em repouso — fica com o humano fora da VM e só é montada em modo `:ro` via `BACKUP_AGE_IDENTITY_FILE` durante `restaurar-host.sh`).
  - `LANGFUSE_*`: todas as senhas/segredos são obrigatórios via `${VAR:?}`; para habilitar observabilidade completa conectando `api` e `worker`, usar `docker compose -f infra/compose.prod.yaml -f infra/compose.langfuse.yaml --env-file ... --profile langfuse up -d --wait`.
- **Cópia cifrada fora da VM**: os diretórios `${BACKUP_HOST_DIR}/<AAAAMMDDTHHMMSSZ>/` já contêm `app-postgres.dump.age`, `qdrant/<colecao>.snapshot.age` (cifrados com `age`, modo `0600`) e `manifest.json` (`0600`). O operador/T-035 deve sincronizar esses diretórios para o destino off-VM escolhido pelo humano após o `training-backup.service` (sem precisar re-cifrar em texto claro).
- **Restauração**: `CONFIRM_WIPE_VOLUMES=SIM BACKUP_AGE_IDENTITY_FILE=/caminho/chave.key infra/backup/restaurar-host.sh <diretorio>` (para prova local com tag `t033-local-test`, definir também `ALLOW_LOCAL_TEST_IMAGE_TAG=1`).

## Governança e limpeza

- `evidencias/T-033/alteracao-casos-r2.txt` e `evidencias/T-033/casos-intactos-r2.txt`: diffs e SHA-256 registrados.
- `evidencias/T-033/validador-r2.txt`: `governança OK: 10 mudança(s), 39 tarefa(s), 48 requisito(s) na spec viva` (exit 0).
- **Limpeza**: 0 contêineres, 0 redes e 0 volumes residuais `ts-t033`; disco com **37 GB livres (88% usado)**.
- Nenhum commit executado.

---

## Complemento focal R2 F1/F2/F3 (`evidencias/T-033/pytest-r2-focal.txt`)

- **Ajustes aplicados (autorizados por delegação)**:
  - **F1** (`infra/tests/test_dep_bkp_backup.py`): decifragem para arquivo temporário `0600` em `/tmp` (removido no `trap`) e conferência de `PGDMP` sem pipe cortado sob `pipefail`. Novo SHA-256: `7216437e2db52472d916b6203715c747b71206772b2a363f3535f749ce7168f1`.
  - **F2** (`infra/tests/test_dep_r2_hardening.py`): filtro de linhas de comentário (`#`) ao verificar ausência de `down -v` em `restaurar-host.sh`.
  - **F3** (`infra/tests/test_dep_r2_hardening.py`): quebra de linha antes de `try:` em `probe_py`. Novo SHA-256 de `test_dep_r2_hardening.py`: `d6a06caed9bcc7ad6ce6f3eb4a30bd26513260f3fa9149167b7f955952ae6ea9`.
  - Diff e hashes registrados em `evidencias/T-033/alteracao-casos-r2-f.txt` e `evidencias/T-033/casos-intactos-r2.txt`.
- **Resultado da focal única (`evidencias/T-033/pytest-r2-focal.txt`)**: **`3 passed in 26.52s`** (exit 0) — fechando **55/55** casos verdes entre `pytest-r2.txt` (52) e `pytest-r2-focal.txt` (3), cobrindo todos os requisitos da T-033 (`DEP-IMG-001`, `DEP-TOP-001`, `DEP-PRX-001`, `DEP-BD-001`, `DEP-SEG-001`, `DEP-BKP-001`), todos os achados R1–R5 e M1–M5/B1–B10/B12, e a migração PyTorch CPU.
- **Imagens finais locais (prontas para a jornada T-035)**:
  - `ghcr.io/caiquesbrito/training-system/api:t033-local-test` — `sha256:e5461dea76e5d693765e006389f69d72148b72264faf126415549248101e0663` (6,95 GB)
  - `ghcr.io/caiquesbrito/training-system/worker:t033-local-test` — `sha256:a330cf6ebca34391620752f87d981e40043d8b2d12bbdb732aa2f628795d02f5` (4,58 GB)
  - `ghcr.io/caiquesbrito/training-system/web:t033-local-test` — `sha256:39e683e3cad952776e008d42e783cd8084bf27be40aac8faffe15b4f400ff844` (422 MB)
  - `ghcr.io/caiquesbrito/training-system/backup:t033-local-test` — `sha256:7b70cc336c3d9b2641b23980764084d4ec0b27253367b9bea1f469d17f31905b` (451 MB)
- **Validador (`evidencias/T-033/validador-r2-focal.txt`)**: exit 1 apenas pelo hash novo de `infra/tests/test_dep_bkp_backup.py` (`7216437e2db52472d916b6203715c747b71206772b2a363f3535f749ce7168f1`) pendente no frontmatter de `T-033.md`.
- **Limpeza**: 0 contêineres, 0 redes e 0 volumes residuais `ts-t033`.

---

## Correção das regressões N1 e N2 da reavaliação OpenAI R2 (`evidencias/T-033/pytest-r2-n1n2-r2.txt`)

- **N1 (`infra/compose.prod.yaml` + `infra/compose.langfuse.yaml`)**: `x-langfuse-common-env` e todas as expressões obrigatórias `${LANGFUSE_...:?}` foram movidas de `infra/compose.prod.yaml` para `infra/compose.langfuse.yaml` (sem reintroduzir nenhum default `changeme` ou chave zero). A pilha básica (`compose.prod.yaml` sem perfil) agora resolve com exit 0 mesmo com todas as variáveis `LANGFUSE_*` vazias/ausentes; o overlay `compose.langfuse.yaml` continua recusando qualquer um dos 9 segredos Langfuse ausentes/vazios nomeando a variável.
- **N2 (`infra/compose.prod.yaml`, serviço `redis`)**: adicionado `CHOWN` em `cap_add` (`[CHOWN, SETGID, SETUID]`) e ajustado o entrypoint para gravar `/tmp/redis.conf` com `umask 077`, `chmod 0600` antes de `chown redis:redis` e `exec docker-entrypoint.sh redis-server /tmp/redis.conf` (sem `--requirepass` na CLI).
- **Novos testes**: `infra/tests/test_dep_r2_n1_n2.py` (`fc37bf03aaf49bfc254d7594db3ea624b865e8eabb3dc533cbbba6e46967a6ca`), cobrindo N1 (pilha básica sem `LANGFUSE_*` + recusa no overlay) e N2 (partida real do contêiner `redis` endurecido até `healthy`, `PING` → `PONG` com auth, `NOAUTH` sem auth, `/tmp/redis.conf` = `redis:600`, senha ausente de `ps`).
- **Ajuste em caso anterior decorrente de N1**: `infra/tests/test_dep_r2_hardening.py` passou a incluir `extra_files=(COMPOSE_LANGFUSE,)` na checagem de segredos Langfuse (diff e SHA-256 novo `241e510b7276e903518bda197f0c6a5489e9a663af2a4b9f9235c9530a42b9f2` em `evidencias/T-033/alteracao-caso-r2-n1.txt`).
- **Evidências preservadas**:
  - `evidencias/T-033/pytest-r2-n1n2.txt`: 18/19 (`Falhou` em N2 por `chmod` depois de `chown` sem `FOWNER`).
  - `evidencias/T-033/pytest-r2-n1n2-r2.txt`: **`19 passed in 6.00s`** (exit 0) — N1, N2 e todos os testes relacionados de `compose`/`seg_env` **`Passou`**.
- **Validador (`evidencias/T-033/validador-r2-n1n2.txt`)**: reportou apenas o hash atualizado de `infra/tests/test_dep_r2_hardening.py` (T-033) e `infra/tests/test_dep_jornada_prod.py` (trabalho concorrente da T-035, não tocado aqui).
- **Limpeza**: 0 contêineres, 0 redes e 0 volumes residuais `ts-t033`.
