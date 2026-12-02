# Imagem de produção da API e do serviço migrate (DEP-IMG-001, ADR-0019, design.md §2).
FROM ghcr.io/astral-sh/uv:0.13.5@sha256:32a7bb39b496babbd997b0a39a4d66c126bdaf5661b302bf6f06abda8deca6ff AS uv_bin

# Estágio dedicado aos pesos do reranker (dependências congeladas com hashes a partir do uv.lock).
FROM docker.io/library/python:3.13.11-slim-bookworm@sha256:20080e807bfc404f8450b185cf0fc95d553462673598549613735f70a5b4d5d0 AS models

COPY --from=uv_bin /uv /uvx /usr/local/bin/

ENV UV_PYTHON_DOWNLOADS=never \
    UV_HTTP_TIMEOUT=120 \
    UV_CONCURRENT_DOWNLOADS=8 \
    HF_HOME=/models/huggingface

COPY apps/api/models-requirements.txt /tmp/models-requirements.txt

RUN mkdir -p /models/huggingface && \
    uv venv /opt/hf-venv && \
    uv pip install --python /opt/hf-venv/bin/python \
      --require-hashes --no-deps \
      -r /tmp/models-requirements.txt && \
    rm -f /tmp/models-requirements.txt && \
    /opt/hf-venv/bin/python -c "from huggingface_hub import snapshot_download; snapshot_download(repo_id='BAAI/bge-reranker-v2-m3', revision='953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e')"

FROM docker.io/library/python:3.13.11-slim-bookworm@sha256:20080e807bfc404f8450b185cf0fc95d553462673598549613735f70a5b4d5d0 AS builder

COPY --from=uv_bin /uv /uvx /usr/local/bin/

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_HTTP_TIMEOUT=120 \
    UV_CONCURRENT_DOWNLOADS=8

COPY pyproject.toml uv.lock ./
COPY packages ./packages
COPY apps/api ./apps/api
COPY apps/worker/pyproject.toml ./apps/worker/pyproject.toml
COPY tools/governanca/pyproject.toml ./tools/governanca/pyproject.toml
COPY evals/pyproject.toml ./evals/pyproject.toml

# Sincroniza training-api e pacotes de domínio do workspace usados por ChatRuntime.
RUN uv sync --frozen --no-dev --no-editable \
      --package training-api \
      --package training-observability \
      --package training-generation \
      --package training-retrieval \
      --package training-ingestion \
      --package training-llm && \
    /app/.venv/bin/python -c "import training_retrieval.reranker as rr; assert rr.MODEL == 'BAAI/bge-reranker-v2-m3' and rr.REVISION == '953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e', (rr.MODEL, rr.REVISION)"

FROM docker.io/library/python:3.13.11-slim-bookworm@sha256:20080e807bfc404f8450b185cf0fc95d553462673598549613735f70a5b4d5d0 AS runtime

RUN apt-get update && \
    apt-get install -y --no-install-recommends libpq5 && \
    rm -rf /var/lib/apt/lists/* && \
    groupadd --gid 10001 app && \
    useradd --uid 10001 --gid 10001 --shell /usr/sbin/nologin --no-create-home app

WORKDIR /app

COPY --from=builder --chown=10001:10001 /app/.venv /app/.venv
COPY --from=models --chown=10001:10001 /models/huggingface /app/.cache/huggingface
COPY --chown=10001:10001 packages/retrieval/calibration/bge-v1.json /app/packages/retrieval/calibration/bge-v1.json
COPY --chown=10001:10001 infra/postgres/grants.sql /app/infra/postgres/grants.sql
COPY --chown=10001:10001 infra/migrate/migrar.py /app/infra/migrate/migrar.py

ENV PATH="/app/.venv/bin:$PATH" \
    HF_HOME=/app/.cache/huggingface \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

USER 10001:10001
EXPOSE 8000

CMD ["uvicorn", "training_api.app:app_from_env", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]
