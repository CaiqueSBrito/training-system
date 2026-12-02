# Imagem de produção do worker de ingestão (DEP-IMG-001, ADR-0019, design.md §2).
FROM ghcr.io/astral-sh/uv:0.13.5@sha256:32a7bb39b496babbd997b0a39a4d66c126bdaf5661b302bf6f06abda8deca6ff AS uv_bin

# Estágio dedicado aos modelos locais do Docling (layout, tableformer e RapidOCR):
# usa o subconjunto congelado com hashes exportado do uv.lock, sem invalidar por mudanças no código.
FROM docker.io/library/python:3.13.11-slim-bookworm@sha256:20080e807bfc404f8450b185cf0fc95d553462673598549613735f70a5b4d5d0 AS models

COPY --from=uv_bin /uv /uvx /usr/local/bin/

ENV UV_PYTHON_DOWNLOADS=never \
    UV_HTTP_TIMEOUT=120 \
    UV_CONCURRENT_DOWNLOADS=8 \
    HF_HOME=/models/huggingface

COPY apps/worker/models-requirements.txt /tmp/models-requirements.txt

RUN mkdir -p /models/huggingface /models/docling && \
    uv venv /opt/docling-venv && \
    uv pip install --python /opt/docling-venv/bin/python \
      --require-hashes --no-deps \
      --default-index https://pypi.org/simple \
      --index https://download.pytorch.org/whl/cpu \
      --index-strategy unsafe-first-match \
      -r /tmp/models-requirements.txt && \
    rm -f /tmp/models-requirements.txt && \
    /opt/docling-venv/bin/python -c "import pathlib, docling.utils.model_downloader as md; md.download_models(output_dir=pathlib.Path('/models/docling'), with_layout=True, with_tableformer=True, with_rapidocr=True, with_easyocr=False, with_code_formula=False, with_picture_classifier=False)"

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
COPY apps/worker ./apps/worker
COPY apps/api/pyproject.toml ./apps/api/pyproject.toml
COPY tools/governanca/pyproject.toml ./tools/governanca/pyproject.toml
COPY evals/pyproject.toml ./evals/pyproject.toml

# Sincroniza training-worker e dependências de ingestão/LLM/observabilidade pelo workspace.
RUN uv sync --frozen --no-dev --no-editable \
      --package training-worker \
      --package training-ingestion \
      --package training-llm \
      --package training-observability

FROM docker.io/library/python:3.13.11-slim-bookworm@sha256:20080e807bfc404f8450b185cf0fc95d553462673598549613735f70a5b4d5d0 AS runtime

RUN apt-get update && \
    apt-get install -y --no-install-recommends libglib2.0-0 libgomp1 libpq5 && \
    rm -rf /var/lib/apt/lists/* && \
    groupadd --gid 10001 app && \
    useradd --uid 10001 --gid 10001 --shell /usr/sbin/nologin --no-create-home app

WORKDIR /app

COPY --from=builder --chown=10001:10001 /app/.venv /app/.venv
COPY --from=models --chown=10001:10001 /models/huggingface /app/.cache/huggingface
COPY --from=models --chown=10001:10001 /models/docling /app/.cache/docling

ENV PATH="/app/.venv/bin:$PATH" \
    HF_HOME=/app/.cache/huggingface \
    DOCLING_ARTIFACTS_PATH=/app/.cache/docling \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

USER 10001:10001

CMD ["training-worker"]
