# Relatório da prova focal final — T-033

Data: 2026-12-02  
Tarefa: `T-033` (empacotar as apps e montar a pilha de produção)  
Comando da prova única: `uv run pytest infra/tests -v` (`evidencias/T-033/pytest.txt`)  
Resultado geral: **Falhou** — **39 passaram, 4 falharam** (em 1037,49 s; sem repetição automática; falhas preservadas com causa exata abaixo).

## Status por requisito

| Requisito | Status | Evidência |
| --- | --- | --- |
| `DEP-IMG-001` | `Passou` | `evidencias/T-033/pytest.txt` (8/8 em `test_dep_img_imagens.py`, incluindo build e auditoria das imagens `api`, `worker`, `web` e carga do reranker offline em `api` com `--network none --read-only`), `evidencias/T-033/build-web-st01-r3.txt`, `evidencias/T-033/triagem-dependencias-web.md` |
| `DEP-PRX-001` | `Passou` | `evidencias/T-033/pytest.txt` (2/2 em `test_dep_prx_caddy.py`, incluindo redirecionamento HTTP→HTTPS, HSTS, cabeçalhos, remoção de `/api`, SSE incremental sem buffer e teardown limpo com `init: true`) |
| `DEP-TOP-001` | `Falhou` | `evidencias/T-033/pytest.txt` (6/7 em `test_dep_top_compose.py`; falhou `test_migrate_sobe_banco_vazio_ate_head_e_termina_com_zero` por causa C1 em `infra/migrate/migrar.py`) |
| `DEP-BD-001` | `Falhou` | `evidencias/T-033/pytest.txt` (1/2 em `test_dep_bd_papeis.py`; falhou `test_papel_execucao_bloqueia_ddl_truncate_disable_trigger_e_executa_dml_legitimo` por causa C1 em `infra/migrate/migrar.py`) |
| `DEP-BKP-001` | `Falhou` | `evidencias/T-033/pytest.txt` (1/2 em `test_dep_bkp_backup.py`; falhou `test_backup_gera_manifesto_e_restauracao_em_pilha_nova_devolve_dados` por causa C1 em `infra/migrate/migrar.py`) |
| `DEP-SEG-001` | `Falhou` | `evidencias/T-033/pytest.txt` (10/11 em `test_dep_seg_env.py`; falhou `test_api_fixa_cookie_secure_true_e_recusa_false` por causa C2 em `infra/tests/conftest.py:80`) |

Nota: os 11 testes de `infra/tests/test_dep_ci_workflow.py` (T-034) também foram coletados por `pytest infra/tests` e passaram integralmente (11/11).

## Imagens construídas e verificadas nesta prova

Todas as 4 imagens foram construídas com a etiqueta `t033-local-test` e auditadas sem `root`, sem `.env`/testes/ferramentas de build:

| Imagem | Image ID | Tamanho | Observações da reconstrução provada |
| --- | --- | --- | --- |
| `ghcr.io/caiquesbrito/training-system/api:t033-local-test` | `2faa5de87993` | 14,4 GB | Reconstruída com `libpq5` no `runtime`, `--package training-observability` no `uv sync`, e pesos do reranker na revisão fixada `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`. Carregamento offline (`--network none --read-only`) **Passou**. |
| `ghcr.io/caiquesbrito/training-system/worker:t033-local-test` | `ad5583053479` | 12,1 GB | Reconstruída com `libpq5`, `libglib2.0-0`, `libgomp1`, `with_rapidocr=True` (OCR preservado, sem desativar funcionalidade para contornar download) e `DOCLING_ARTIFACTS_PATH=/app/.cache/docling`. |
| `ghcr.io/caiquesbrito/training-system/web:t033-local-test` | `b789379aeb7f` | 419 MB | Reconstruída com `apps/web/.npmrc` copiado antes do `npm ci` (carência ADR-0007), `prebuild` real (`scripts/check-openapi.mjs` via `uv`/`training-api`/`training-observability` + `libpq5`) e Next.js 16 `standalone` (`USER node`). Triagem de `npm audit --omit=dev` (0 vulnerabilidades) e `EBADENGINE` (só `devDependencies`) em `evidencias/T-033/triagem-dependencias-web.md`. |
| `ghcr.io/caiquesbrito/training-system/backup:t033-local-test` | `04eada008edd` | 431 MB | Base `postgres:17.11-alpine` pelo mesmo digest do `app-postgres`, `USER 70:70`, `curl` + `jq`, `backup.sh` e `restaurar.sh`. |

## Dimensionamento e parâmetros registrados

- **Memória do `worker` (dado T-028 R5)**: pico residente medido de **2,66 GB** (virtual 14,1 GB; `RLIMIT_DATA` 4 GiB / `RLIMIT_AS` 16 GiB). Em `infra/compose.prod.yaml`, `worker` está configurado com `mem_limit: 5g` (> 2,66 GB com folga e acima de `WORKER_MEMORY_BYTES=4294967296` = 4 GiB) e `stop_grace_period: 600s` + `init: true`.
- **`API_CSRF_SECRET` (T-037 R2)**: exigido como variável obrigatória sem valor preenchido em `.env.production.example` e injetado apenas em `api` no `infra/compose.prod.yaml` (mínimo 32 bytes UTF-8 e distinto de `API_ATTEMPT_KEY_SECRET`, validado por `ApiSettings`).
- **Encaminhamento de sinais (`init: true`)**: adicionado em `api`, `worker` e `web` no `infra/compose.prod.yaml`, corrigindo o timeout de teardown (`down -v`) do Caddy (`test_dep_prx_caddy.py` passou integralmente).

## Causas exatas das 4 falhas preservadas

### C1 — `infra/migrate/migrar.py:109-116` (afeta 3 testes: `test_dep_bd_papeis`, `test_dep_top_compose`, `test_dep_bkp_backup`)

Erro exato registrado em `evidencias/T-033/pytest.txt` (linhas 99, 151 e 222):

```
migrate FALHOU: UndefinedTable: relation "public.pg_statistic" does not exist
```

**Causa**: a consulta de verificação #5 em `infra/migrate/migrar.py` usa `SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND NOT has_table_privilege(%s, format('public.%%I', tablename), 'SELECT')`. O planejador do PostgreSQL 17 avaliou `has_table_privilege(..., format('public.%I', tablename), 'SELECT')` sobre linhas do catálogo (`pg_catalog.pg_statistic`) antes de aplicar o predicado `schemaname = 'public'`, gerando `UndefinedTable`.  
**Correção necessária (no escopo T-033)**: consultar diretamente `pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') AND NOT has_table_privilege(%s, c.oid, 'SELECT')` (usando `c.oid` diretamente, imune a reordenação do planejador) e reconstruir a camada final da imagem `api` (o `builder` pesado fica 100% em cache).

### C2 — `infra/tests/conftest.py:80` (afeta 1 teste: `test_dep_seg_env.py::test_api_fixa_cookie_secure_true_e_recusa_false`)

Erro exato registrado em `evidencias/T-033/pytest.txt` (linhas 182-184):

```
AssertionError: Regex pattern did not match.
  Expected regex: 'cookie_secure|Secure'
  Actual message: 'API_CSRF_SECRET deve ter pelo menos 32 bytes UTF-8'
```

**Causa**: `infra/tests/conftest.py:80` (caso congelado anterior à T-037 R2) define `"API_CSRF_SECRET": "test-csrf-secret-synthetic-07"`, que tem **29 bytes** (< 32 bytes exigidos por `ApiSettings.from_env`). A validação de comprimento de `API_CSRF_SECRET` dispara antes da validação de `API_COOKIE_SECURE=false`.  
**Correção necessária (exige autorização para editar o caso congelado `conftest.py`)**: estender o valor sintético de `API_CSRF_SECRET` em `conftest.py:80` para pelo menos 32 bytes UTF-8 (distinto de `API_ATTEMPT_KEY_SECRET`), sem alterar nenhuma asserção de `test_dep_seg_env.py`.

## Evidências e governança

- `evidencias/T-033/pytest.txt`: saída completa da prova única (`39 passed, 4 failed`, exit 1).
- `evidencias/T-033/alteracao-casos-b2-b3.txt`: diff exato e hashes SHA-256 antigos/novos dos 3 casos ajustados sob autorização B2/B3.
- `evidencias/T-033/casos-intactos.txt`: SHA-256 atual de todos os 8 arquivos em `infra/tests/`.
- `evidencias/T-033/validador.txt`: `uv run validar-governanca` → `governança OK: 10 mudança(s), 38 tarefa(s), 48 requisito(s) na spec viva` (exit 0).
- `evidencias/T-033/triagem-dependencias-web.md`: triagem de `.npmrc`, `npm audit --omit=dev` e `EBADENGINE`.
- `evidencias/T-033/build-web-standalone.txt`, `build-web-st01.txt`, `build-web-st01-r2.txt`, `build-web-st01-r3.txt`, `prova-web-st01.md`: histórico completo e preservado da imagem `web`.
- **Limpeza de projetos Compose descartáveis**: conferido após o término (`docker ps -a`, `docker network ls`, `docker volume ls` filtrados por `ts-t033`): **0 contêineres, 0 redes e 0 volumes residuais**.
- Nenhum commit executado.

---

## Complemento focal pós-C1/C2 (`evidencias/T-033/pytest-focal-c1c2.txt`)

- **C1 aplicado**: `infra/migrate/migrar.py` (verificação #5) reescrito para consultar `pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') AND NOT has_table_privilege(%s, c.oid, 'SELECT')`.
- **C2 aplicado (autorizado por delegação)**: `infra/tests/conftest.py:80` atualizado para `API_CSRF_SECRET="test-csrf-secret-synthetic-07-32bytes"` (37 bytes UTF-8, distinto de `API_ATTEMPT_KEY_SECRET`); diff e hashes antigo/novo registrados em `evidencias/T-033/alteracao-caso-c2.txt` (novo SHA-256: `75a91a9819d8d1c2058e9d98f3c2012b7677fc02740ab1512064b8d79e9fe710`).
- **Imagens locais usadas nesta prova focal**:
  - `ghcr.io/caiquesbrito/training-system/api:t033-local-test` (`0518354a9c9d`, 14,4 GB — reconstruída com o novo `migrar.py`)
  - `ghcr.io/caiquesbrito/training-system/backup:t033-local-test` (`910a2df8cbd2`, 431 MB)
  - `ghcr.io/caiquesbrito/training-system/worker:t033-local-test` (`ad5583053479`, 12,1 GB)
  - `ghcr.io/caiquesbrito/training-system/web:t033-local-test` (`b789379aeb7f`, 419 MB)
- **Resultado da prova focal única (`pytest-focal-c1c2.txt`, 34,17 s)**: **3 passaram, 1 falhou**:
  - `test_dep_bkp_backup.py::test_backup_gera_manifesto_e_restauracao_em_pilha_nova_devolve_dados` → **`Passou`** (`DEP-BKP-001` completo: backup + auditoria `0700`/`0600` sob `USER 70:70` + restauração em pilha nova + Qdrant + Postgres + `DROP TABLE` recusado com `42501`).
  - `test_dep_seg_env.py::test_api_fixa_cookie_secure_true_e_recusa_false` → **`Passou`** (`DEP-SEG-001` completo).
  - `test_dep_top_compose.py::test_migrate_sobe_banco_vazio_ate_head_e_termina_com_zero` → **`Passou`** (`DEP-TOP-001` completo).
  - `test_dep_bd_papeis.py::test_papel_execucao_bloqueia_ddl_truncate_disable_trigger_e_executa_dml_legitimo` → **`Falhou`** na linha 159 (após `migrate` passar e todas as 11 sondas negativas `42501` passarem): `SELECT rolsuper || ',' || ...` no PostgreSQL 17 retorna `'false,false,false,false,false,false'` (cast de `boolean` para `text` na concatenação `||`), mas o caso congelado compara com `'f,f,f,f,f,f'`. Todos os 6 atributos do papel de execução estão corretamente `false`.
- **Validador (`evidencias/T-033/validador-c1c2.txt`)**: exit 1 apenas pelo hash de `infra/tests/conftest.py` ainda não atualizado no frontmatter de `T-033.md` pelo coordenador (novo SHA-256: `75a91a9819d8d1c2058e9d98f3c2012b7677fc02740ab1512064b8d79e9fe710`).
- **Limpeza**: 0 contêineres, 0 redes e 0 volumes residuais `ts-t033`.

---

## Prova final completa pós-L159 (`evidencias/T-033/pytest-final.txt`)

- **Ajuste L159 aplicado (autorizado por delegação)**: `infra/tests/test_dep_bd_papeis.py:159` passou a comparar `role_flags == "false,false,false,false,false,false"`. Diff e SHA-256 antigo/novo registrados em `evidencias/T-033/alteracao-caso-l159.txt` (novo SHA-256: `05647f941ae1400fc20aabdc5d3872e636729aea8640c2ec16229a4518a393e9`). Todos os hashes finais estão em `evidencias/T-033/casos-intactos-final.txt`.
- **Comando**: `uv run pytest infra/tests -v -m "not jornada_prod"` (457,29 s; 1 desmarcado da T-035).
- **Resultado**: **43 passaram, 2 falharam** (nos 32 casos da T-033: **31 passaram, 1 falhou**):
  - `DEP-IMG-001`: **Passou** (8/8 em `test_dep_img_imagens.py`).
  - `DEP-TOP-001`: **Passou** (7/7 em `test_dep_top_compose.py`).
  - `DEP-PRX-001`: **Passou** (2/2 em `test_dep_prx_caddy.py`).
  - `DEP-SEG-001`: **Passou** (11/11 em `test_dep_seg_env.py`).
  - `DEP-BKP-001`: **Passou** (2/2 em `test_dep_bkp_backup.py`).
  - `DEP-BD-001`: **Falhou** (1/2 em `test_dep_bd_papeis.py`): em `test_papel_execucao_bloqueia_ddl_truncate_disable_trigger_e_executa_dml_legitimo` (linha 233), `migrate`, todas as 11 sondas negativas `42501`, `pg_roles` (`false,false,false,false,false,false`), `owned_count == 0`, `bad_privs == 0`, `alembic_version`, `procrastinate_register_worker_v1`, `procrastinate_unregister_worker_v1` e o `INSERT INTO app_user ... RETURNING email` **executaram com `rc == 0`**, mas o `psql -tAc` sem `-q` imprime o command tag `INSERT 0 1` na segunda linha (`'sonda@example.invalid\nINSERT 0 1' != 'sonda@example.invalid'`). Trata-se de defeito de formatação de saída do helper `_exec_psql` no caso congelado (`-q` ausente em `test_dep_bd_papeis.py:69`).
  - Fora do escopo T-033: `test_dep_ci_workflow.py` (T-034) **11/11 Passou**; `test_dep_jornada_prod.py` (T-035) 1/2 Passou e 1 Falhou por placeholders `[A preencher` ainda pendentes da Fase 2 da T-035.
- **Imagens locais usadas (tags e digests)**:
  - `ghcr.io/caiquesbrito/training-system/api:t033-local-test` — `sha256:6f2934746843fabf929864a1d8be0cc7e10c572399561c622ecaa3cc6dabf229` (14,4 GB)
  - `ghcr.io/caiquesbrito/training-system/worker:t033-local-test` — `sha256:49f22949e8dd198648bb6d4044d4e16447fc3a9215e0e2bc7573466bc160d62e` (12,1 GB)
  - `ghcr.io/caiquesbrito/training-system/web:t033-local-test` — `sha256:df306ce60b33c7b5ce3c0e2d2e7f5b694112d3edf7568fe18abf2cfebaf83353` (419 MB)
  - `ghcr.io/caiquesbrito/training-system/backup:t033-local-test` — `sha256:bf7c0977705c3e230712e427364aec98787a3b6259b20adc8fcdb1600bde876e` (431 MB)
- **Validador (`evidencias/T-033/validador-final.txt`)**: `governança OK: 10 mudança(s), 38 tarefa(s), 48 requisito(s) na spec viva` (exit 0).
- **Limpeza**: 0 contêineres, 0 redes e 0 volumes residuais `ts-t033`.

---

## Prova focal final DEP-BD-001 pós-`psql -q` (`evidencias/T-033/pytest-focal-bd.txt`)

- **Ajuste aplicado (autorizado por delegação)**: adicionado `-q` ao `psql` em `_exec_psql` (`infra/tests/test_dep_bd_papeis.py:70`), sem outra mudança. Diff e SHA-256 antigo/novo registrados em `evidencias/T-033/alteracao-caso-psql-q.txt` (novo SHA-256: `bc59ad63c7e09cb689e9b013fc9f85c60031a83747aaf24bd879d69ad5d897a1`); `evidencias/T-033/casos-intactos-final.txt` atualizado.
- **Resultado (`evidencias/T-033/pytest-focal-bd.txt`)**: **`2 passed in 9.39s`** (exit 0) — `DEP-BD-001` **`Passou`** (todas as 11 sondas negativas `42501`, `pg_roles`, `owned_count == 0`, `bad_privs == 0`, `alembic_version`, `procrastinate_register/unregister`, `INSERT` em `app_user`, imutabilidade `23514` + `FOR UPDATE` em `document_version`/`chunk` e upsert `ON CONFLICT DO UPDATE` em `chat_continuation`).
- **Síntese T-033 (32/32 casos verdes em `pytest-final.txt` + `pytest-focal-bd.txt`)**: `DEP-IMG-001`, `DEP-TOP-001`, `DEP-PRX-001`, `DEP-BD-001`, `DEP-SEG-001` e `DEP-BKP-001` todos com evidência **`Passou`**.
- **Validador (`evidencias/T-033/validador-bd.txt`)**: exit 1 apenas pelo hash novo de `infra/tests/test_dep_bd_papeis.py` (`bc59ad63c7e09cb689e9b013fc9f85c60031a83747aaf24bd879d69ad5d897a1`) pendente de atualização no frontmatter de `T-033.md` pelo coordenador.
- **Limpeza**: 0 contêineres, 0 redes e 0 volumes residuais `ts-t033`.
