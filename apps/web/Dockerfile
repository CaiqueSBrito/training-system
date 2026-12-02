# Imagem de produção da web Next.js 16 em modo standalone (DEP-IMG-001, ADR-0019, design.md §2).
# O estágio builder usa o contexto do monorepo para executar o prebuild real (WEB-TIP-001: check-openapi.mjs via uv/training-api).
FROM ghcr.io/astral-sh/uv:0.13.5@sha256:32a7bb39b496babbd997b0a39a4d66c126bdaf5661b302bf6f06abda8deca6ff AS uv_bin

FROM docker.io/library/node:22.23.5-bookworm-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb AS node_bin

FROM docker.io/library/python:3.13.11-slim-bookworm@sha256:20080e807bfc404f8450b185cf0fc95d553462673598549613735f70a5b4d5d0 AS builder

COPY --from=uv_bin /uv /uvx /usr/local/bin/
COPY --from=node_bin /usr/local/bin/node /usr/local/bin/node
COPY --from=node_bin /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN apt-get update && \
    apt-get install -y --no-install-recommends libpq5 && \
    rm -rf /var/lib/apt/lists/* && \
    ln -sf /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm && \
    ln -sf /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx

WORKDIR /repo

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    NEXT_TELEMETRY_DISABLED=1

# Workspace Python mínimo para a conferência real do OpenAPI no prebuild (WEB-TIP-001).
COPY pyproject.toml uv.lock ./
COPY packages ./packages
COPY apps/api ./apps/api
COPY apps/worker/pyproject.toml ./apps/worker/pyproject.toml
COPY tools/governanca/pyproject.toml ./tools/governanca/pyproject.toml
COPY evals/pyproject.toml ./evals/pyproject.toml

RUN uv sync --frozen --no-dev --no-editable \
      --package training-api \
      --package training-observability

# Dependências Node e código da web em /repo/apps/web (preserva repoRoot = ../.. em scripts/check-openapi.mjs).
WORKDIR /repo/apps/web
COPY apps/web/package.json apps/web/package-lock.json apps/web/.npmrc ./
RUN npm ci

COPY apps/web ./
RUN mkdir -p public && UV_FROZEN=1 UV_NO_SYNC=1 npm run build

FROM docker.io/library/node:22.23.5-bookworm-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb AS runtime

WORKDIR /app

ENV NODE_ENV=production \
    PORT=3000 \
    HOSTNAME=0.0.0.0 \
    NEXT_TELEMETRY_DISABLED=1

# Remove ferramentas de build (npm/yarn/corepack) da camada final.
RUN rm -rf /usr/local/lib/node_modules/npm /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack /opt/yarn*

COPY --from=builder --chown=node:node /repo/apps/web/.next/standalone ./
COPY --from=builder --chown=node:node /repo/apps/web/.next/static ./.next/static
COPY --from=builder --chown=node:node /repo/apps/web/public ./public

USER node
EXPOSE 3000

CMD ["node", "server.js"]
