# Diagnóstico dos CIs 46902390968 e 46923872244 — T-034

Base: logs do run `46923872244` (job Python `143612853326`, job Web `143612853387`, job Build web `143612853664`). Sem rerun disparado.

## 1. Correções aplicadas em `.github/workflows/ci.yml`

1. **Build da imagem `web`**: `context` alterado de `apps/web` para `.` nas matrizes de `build-images` e `publish-ghcr`, alinhado aos `COPY` a partir da raiz em `apps/web/Dockerfile`.
2. **Job `web`**: `uv sync --frozen --package training-api --package training-observability` (na raiz), com `UV_FROZEN=1` e `UV_NO_SYNC=1` nos passos `npm test` e `npm run build` (igual a `apps/web/Dockerfile`).
3. **Job `python-tests`**:
   - Removido `LANGFUSE_TRACING_ENABLED: "false"` do `env` global do job, que desligava o tracing nos 7 testes de `packages/observability/tests/test_resiliencia.py` (2) e `packages/observability/tests/test_spans_e_adk.py` (5).
   - Adicionado passo que gera valores sintéticos efêmeros (`openssl rand -hex 32` em `$GITHUB_ENV`) para `API_ATTEMPT_KEY_SECRET`, `API_CSRF_SECRET` e `QDRANT_API_KEY` (sem chaves reais), eliminando 200 erros + 10 falhas de configuração em `apps/api/tests/*`.

## 2. Testes congelados que dependem de ambiente sem marcador (não alterados)

Nenhum teste congelado foi editado. Os arquivos abaixo ainda falharão no CI até receberem marcador/skip ou correção pelos papéis donos:

| Arquivo | Qtd | Erro no CI (`46923872244`) | Motivo |
| --- | --- | --- | --- |
| `packages/retrieval/tests/test_vizinhos_subsecao.py` | 5 erros | `ValueError: sem GEMINI_API_KEY` | Fixture `neighbors` (linha 41) chama `ModelSettings.from_env()` para instanciar `EmbeddingsOnly(GeminiModels)` com juiz de injeção real, sem marcador pytest nem `pytest.skip('sem GEMINI_API_KEY')`. |
| `packages/retrieval/tests/test_vizinhos_prefixo.py` | 3 erros | `ValueError: sem GEMINI_API_KEY` | Importa a mesma fixture `neighbors` de `test_vizinhos_subsecao.py`, sem marcador nem skip. |
| `packages/retrieval/tests/test_vizinhos_ressalvas.py` | 3 erros | `ValueError: sem GEMINI_API_KEY` | Importa a mesma fixture `neighbors` de `test_vizinhos_subsecao.py`, sem marcador nem skip. |
| `packages/retrieval/tests/test_vizinhos_observabilidade.py` | 1 erro | `ValueError: sem GEMINI_API_KEY` | Importa a mesma fixture `neighbors` de `test_vizinhos_subsecao.py`, sem marcador nem skip. |
| `packages/ingestion/tests/test_ressalvas_protocolo.py::test_T013_judge_metadata_matches_exact_request_and_changes_with_settings` | 1 falha | `assert (0 == 0 and 59.999988708000046 == 60)` | Linha 294 compara igualdade exata `captured['timeout'] == 60` contra `timeout` derivado de `deadline - time.monotonic()` (precisão/corrida de relógio). |

## 3. Verificações locais

- `uv run --no-sync pytest infra/tests/test_dep_ci_workflow.py -v`: **11 passed in 0.09s** (`evidencias/T-034/pytest.txt`).
- Checagem estática YAML de `.github/workflows/ci.yml`: **OK** (`act` e `actionlint` não instalados localmente).
- `uv run --no-sync validar-governanca`: sem erros na T-034; 2 erros externos à T-034 em `T-033.md` e `T-035.md` (`evidencias/T-034/validador.txt`).
