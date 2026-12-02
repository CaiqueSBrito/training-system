# Diagnóstico da falha de ingestão na T-035 (`falhou/erro_interno` em ~5,5 s)

Data: 2026-12-02  
Dispatch: `ctx_e1d5c232b3ac` (T-033)

## Causa exata reproduzida em pilha mínima descartável

Reproduzido em pilha mínima descartável (`app-postgres`, `qdrant`, `migrate`, `worker`) enfileirando 1 documento Markdown com chave sintética (sem chamada paga válida):

- Estado final em 5 s: `falhou|erro_interno` (`WARNING Ingestão interrompida: categoria=internal tipo=IngestionStageError`).
- Exceção original capturada antes da sanitização em `training_ingestion/protocol.py:101`:

```text
  File "/app/.venv/lib/python3.13/site-packages/training_llm/__init__.py", line 212, in _embed
    record_attempts("embedding",budget.attempts)
  File "/app/.venv/lib/python3.13/site-packages/training_llm/retry.py", line 87, in record_attempts
    from opentelemetry import trace
ModuleNotFoundError: No module named 'opentelemetry'
```

- **Origem**: o commit `6fb4910` (T-039) passou a chamar `training_llm.retry.record_attempts(...)` no bloco `finally:` de `_embed`, que faz `from opentelemetry import trace`. Diferente de `apps/api/Dockerfile`, `apps/worker/Dockerfile:23-26` sincronizava apenas `training-worker`, `training-ingestion` e `training-llm`, sem `--package training-observability` (que provê `opentelemetry-api`).
- **Observação fora do escopo T-033 (`rag-backend`)**: `packages/llm/pyproject.toml` também não declara `opentelemetry-api` diretamente, dependendo de `training-observability` no ambiente.

## Correção aplicada no escopo T-033

- `apps/worker/Dockerfile:23-27`: adicionado `--package training-observability` ao `uv sync`.
- `infra/tests/test_dep_r2_n1_n2.py`: adicionado `test_worker_contem_opentelemetry_e_observabilidade_para_record_attempts` (prova offline com `--network none --read-only` importando `opentelemetry.trace`, `training_observability` e chamando `record_attempts('embedding', 1)`).

## Resultado da prova focal (`evidencias/T-033/pytest-r3-worker-otel.txt`)

- `test_n1_pilha_basica_resolve_com_todas_variaveis_langfuse_vazias_e_overlay_recusa`: **Passou**.
- `test_n2_redis_endurecido_inicia_saudavel_le_conf_0600_e_exige_auth_sem_senha_em_ps`: **Passou**.
- `test_worker_contem_opentelemetry_e_observabilidade_para_record_attempts` e `test_imagem_construida_nao_roda_como_root_nem_contem_segredos_ou_testes[worker]`: **Falhou** por `subprocess.TimeoutExpired` (1200 s) durante `docker compose build worker` (a alteração da camada `uv sync` invalidou a camada seguinte `docling.utils.model_downloader.download_models`, cujo download externo excedeu 1200 s; OCR não foi desativado para contornar o download).
- Imagem `worker:t033-local-test` local permanece na versão anterior (`sha256:a330cf6ebca34391620752f87d981e40043d8b2d12bbdb732aa2f628795d02f5`) até a conclusão do rebuild do `worker`.
