# Relatório R4 — R3-01 (`models-requirements.txt` congelado com hashes), T-034 (isolamento), N-B1/N-B2 e coleção Qdrant com `@` (T-033)

- **Data UTC**: 2026-12-02T19:31Z
- **Despacho**: `ctx_8d1936e7932e` (`task_8cec714e3baa`, complementos `msg_174cb376ad6d` e `msg_7dfc309443fe`).

## 1. Correções aplicadas

1. **R3-01 (estágio `models` congelado a partir do `uv.lock` com hashes)**:
   - Gerados `apps/api/models-requirements.txt` (79 hashes SHA-256) e `apps/worker/models-requirements.txt` (533 hashes SHA-256) via `uv export --frozen --no-dev --no-emit-project --no-emit-workspace --no-header --format requirements.txt` (pacotes `training-retrieval` e `training-ingestion` podados aos subconjuntos de download de modelos).
   - `apps/api/Dockerfile` e `apps/worker/Dockerfile` copiam apenas o respectivo `models-requirements.txt` no estágio `AS models` (sem `packages/`, código ou `uv.lock`) e instalam com `uv pip install --require-hashes --no-deps -r /tmp/models-requirements.txt`, sem `--index-strategy unsafe-best-match` (`worker` usa `--default-index https://pypi.org/simple --index https://download.pytorch.org/whl/cpu --index-strategy unsafe-first-match` exclusivamente sob `--require-hashes --no-deps`; `api` usa somente PyPI padrão). Adicionados `UV_HTTP_TIMEOUT=120` e `UV_CONCURRENT_DOWNLOADS=8` contra timeouts transitórios de download.
   - Novo teste em `infra/tests/test_dep_r4_models_lock_e_isolamento.py` falha se `apps/{api,worker}/models-requirements.txt` divergir do `uv export --frozen` atual do `uv.lock` ou se os Dockerfiles abandonarem `--require-hashes --no-deps -r` ou reintroduzirem `unsafe-best-match`.
2. **T-034 (isolamento de ambiente em `run_compose`)**:
   - `infra/tests/conftest.py::run_compose` agora remove do ambiente do subprocesso todas as variáveis gerenciadas (`sample_prod_env`, `REQUIRED_SECRETS` e `LANGFUSE_*`) herdadas do shell/CI, garantindo que o Docker Compose avalie exclusivamente o `--env-file` sintético sem afrouxar nenhuma asserção.
   - Alteração de caso congelado autorizada por delegação registrada com diff e SHA-256 em `evidencias/T-033/alteracao-caso-r4-env.txt` (`sha256_novo`: `4a4a44c2e6fe0dd7b7165130d974b0a22708407af6f8926d0ddd882417151d72`).
3. **N-B1 e N-B2 (`infra/backup/restaurar-host.sh`)**:
   - **N-B1**: `PGPASSWORD` é exportada no ambiente (`export PGPASSWORD="${MIG_PASS}"`, com `trap 'unset PGPASSWORD'`) e repassada ao `docker compose run` como `-e PGPASSWORD` sem valor em argv.
   - **N-B2**: removida a supressão `|| true` em `docker volume rm -f`; o script remove cada volume existente e confere com `docker volume inspect` que o volume foi eliminado antes do `compose up`, falhando fechado caso persista.
4. **Nome real da coleção do Qdrant (`gemini-embedding-2@3072@fmt-v1`)**:
   - `infra/backup/backup.sh` e `infra/backup/restaurar.sh` agora validam coleções com `validate_collection_name` (`^[A-Za-z0-9][A-Za-z0-9_.@-]*$`, recusando `..`, `/`, `\` e espaços/controles, lendo linha a linha sem word-splitting), percent-encodam o nome na URL via `jq -rn --arg c "$col" '$c|@uri'` e mantêm o nome literal em `qdrant/<col>.snapshot.age`.
   - `infra/tests/test_dep_bkp_backup.py` atualizado para a coleção `gemini-embedding-2@3072@fmt-v1` (alteração autorizada registrada em `evidencias/T-033/alteracao-caso-r4-bkp.txt`, `sha256_novo`: `5971b85cedae18ee627b41428fba98c1c081cff61b6673e12f304146ee406fc3`), além de testes negativos (`../x`, `a/b`, `nome com espaco`, `a..b`, etc.) em `infra/tests/test_dep_r4_models_lock_e_isolamento.py`.

## 2. Evidências e resultados

| Verificação | Evidência | Status | Detalhe |
| --- | --- | --- | --- |
| Build R4 tentativa 1 (preservada) | `evidencias/T-033/build-worker-api-r4-locked-models.txt` | `Falhou` | Erro transitório de DNS em `pypdfium2==5.15.2` (356s, exit 1) |
| Build R4 tentativa 2 (preservada) | `evidencias/T-033/build-worker-api-r4-locked-models-r2.txt` | `Falhou` | Timeout transitório de download em `regex==2026.11.15` (206s, exit 1) |
| Build R4 final (`api`, `worker`, `backup`) | `evidencias/T-033/build-worker-api-r4-locked-models-r3.txt` | `Passou` | Exit `0` para os 3 serviços (`1089s`) |
| Prova focal R4 (34 testes) | `evidencias/T-033/pytest-r4-final.txt` | `Passou` | `34 passed in 43.50s`, exit `0` (R4 lock/hashes/isolamento/N-B1/N-B2/coleção `@`, 13 casos de `test_dep_seg_env.py`, N1/N2/worker otel, backup/restore real com `gemini-embedding-2@3072@fmt-v1`, imagens `api`/`worker`) |
| Validador de governança | `evidencias/T-033/validador-r4.txt` | `Falhou` (esperado antes da atualização de hashes pelo coordenador) | Acusa exclusivamente os 2 hashes atualizados de `conftest.py` e `test_dep_bkp_backup.py` em `T-033.md` (frontmatter intocado pelo worker) |
| Limpeza `ts-t033-*` | Verificação direta Docker | `Passou` | `0` contêineres, `0` redes, `0` volumes |

## 3. Hashes de testes para atualização pelo coordenador em `T-033.md`

- `infra/tests/conftest.py`: `4a4a44c2e6fe0dd7b7165130d974b0a22708407af6f8926d0ddd882417151d72`
- `infra/tests/test_dep_bkp_backup.py`: `5971b85cedae18ee627b41428fba98c1c081cff61b6673e12f304146ee406fc3`
- `infra/tests/test_dep_r4_models_lock_e_isolamento.py` (novo): `26b789a0cbb4077edcc372b1eb972d2bf7b8289c4c4bd86c363001cc2c0f4743`

## 4. Imagens finais locais (prontas para T-035 R4)

| Serviço | Tag | Image ID (SHA-256) | Tamanho |
| --- | --- | --- | --- |
| `api` | `ghcr.io/caiquesbrito/training-system/api:t033-local-test` | `sha256:4d9fdf69d73a25462bcd14e522ad01a78bddfa7b221a8251a25407f23d084650` | 6.95 GB (`6952774372` B) |
| `worker` | `ghcr.io/caiquesbrito/training-system/worker:t033-local-test` | `sha256:c295d192e59a2652d9aa0dd18d5d21cb216383a2916cd67f52ffeedcbc0bbe84` | 4.61 GB (`4605208847` B) |
| `web` | `ghcr.io/caiquesbrito/training-system/web:t033-local-test` | `sha256:39e683e3cad952776e008d42e783cd8084bf27be40aac8faffe15b4f400ff844` | 422 MB (`422112544` B) |
| `backup` | `ghcr.io/caiquesbrito/training-system/backup:t033-local-test` | `sha256:ed3a43d8a92faf76d997dcc2cea7b12c32d8306f7979bc6e0cff2b26a6361310` | 451 MB (`450898022` B) |
