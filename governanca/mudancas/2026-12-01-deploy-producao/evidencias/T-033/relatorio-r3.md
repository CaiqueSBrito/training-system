# Relatório R3 — Estágio `models` dedicado, build fora do pytest e prova focal (T-033)

- **Data UTC**: 2026-12-02T18:41Z
- **Base git**: `6e8aede` (`fix(llm): declara opentelemetry-api; corrige Langfuse opcional, Redis e testes do CI`)
- **Escopo**: reordenação de `apps/api/Dockerfile` e `apps/worker/Dockerfile` com estágio `AS models` dedicado, build fora do pytest e prova focal R3 (N1, N2, `worker` com `opentelemetry`/`record_attempts` e imagens `api`/`worker`).

## 1. Alterações nos Dockerfiles

- **`apps/api/Dockerfile`**: adicionado estágio `AS models` independente de `COPY packages`/`apps` e `uv.lock`, instalando apenas `huggingface-hub==1.33.0` e executando `snapshot_download(repo_id='BAAI/bge-reranker-v2-m3', revision='953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e')` em `/models/huggingface`. O estágio `builder` mantém a validação de `rr.MODEL` e `rr.REVISION`; o `runtime` copia `/models/huggingface` de `models` e `/app/.venv` de `builder`, preservando `HF_HUB_OFFLINE=1` e `TRANSFORMERS_OFFLINE=1`.
- **`apps/worker/Dockerfile`**: adicionado estágio `AS models` independente de `COPY packages`/`apps` e `uv.lock`, instalando versões fixadas (`torch==2.15.0+cpu`, `torchvision==0.29.2+cpu`, `docling==2.150.1`, `rapidocr==3.10.0`) via índice CPU da PyTorch e baixando modelos Docling (`with_layout=True`, `with_tableformer=True`, `with_rapidocr=True`, OCR mantido ativo) em `/models/docling`. O estágio `builder` sincroniza `training-worker`, `training-ingestion`, `training-llm` e `training-observability`; o `runtime` copia `/models/huggingface` e `/models/docling` de `models` e `/app/.venv` de `builder`, preservando `HF_HUB_OFFLINE=1` e `TRANSFORMERS_OFFLINE=1`.

## 2. Evidências e resultados

| Verificação | Evidência | Status | Detalhe |
| --- | --- | --- | --- |
| Build fora do pytest (`worker` e `api`) | `evidencias/T-033/build-worker-api-models-stage.txt` | `Passou` | `docker compose --progress plain -f infra/compose.prod.yaml --env-file <sintético> build worker api`, exit `0`, duração `341s` |
| Prova focal R3 (9 testes) | `evidencias/T-033/pytest-r3-final.txt` | `Passou` | 9 passed in `21.09s` (N1, N2, `worker` `opentelemetry`/`record_attempts`, static multi-stage/digest/offline, non-root/no-secrets `api`/`worker`, `api` reranker offline `--network none --read-only`) |
| Validador de governança | `evidencias/T-033/validador-r3.txt` | `Passou` | `governança OK: 10 mudança(s), 39 tarefa(s), 65 requisito(s) na spec viva`, exit `0` |
| Limpeza de recursos `ts-t033-*` | Verificação direta Docker | `Passou` | `0` contêineres, `0` redes, `0` volumes residuais |

## 3. Imagens locais prontas para T-035

| Serviço | Tag | Image ID (SHA-256) | Tamanho |
| --- | --- | --- | --- |
| `api` | `ghcr.io/caiquesbrito/training-system/api:t033-local-test` | `sha256:60334af0e796e54a56756973e6130eca287c54eac290f20300089a1b607f151c` | 6.95 GB (`6952804531` B) |
| `worker` | `ghcr.io/caiquesbrito/training-system/worker:t033-local-test` | `sha256:89aa218995058f6351efcc28ee814dc35e15451aa13ef2ef0131b5ee2250ce02` | 4.61 GB (`4605213956` B) |
| `web` | `ghcr.io/caiquesbrito/training-system/web:t033-local-test` | `sha256:39e683e3cad952776e008d42e783cd8084bf27be40aac8faffe15b4f400ff844` | 422 MB (`422112544` B) |
| `backup` | `ghcr.io/caiquesbrito/training-system/backup:t033-local-test` | `sha256:7b70cc336c3d9b2641b23980764084d4ec0b27253367b9bea1f469d17f31905b` | 451 MB (`450897735` B) |
