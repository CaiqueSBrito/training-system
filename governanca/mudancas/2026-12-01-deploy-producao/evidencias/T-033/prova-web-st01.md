# Prova da imagem `web` standalone após correção de ST-01 (T-033)

Data: 2026-12-02  
Entendimento confirmado (`msg_799120d04800` e `msg_a9a299488e2d`): **não** contornar `prebuild` chamando `next build` diretamente; a conferência real de divergência OpenAPI (`WEB-TIP-001`, `scripts/check-openapi.mjs` via `uv run --package training-api`) permanece obrigatória no estágio `builder`.

## Correções aplicadas (escopo T-033, sem editar `package.json`, `apps/web/next.config.ts` nem casos congelados)

1. `infra/compose.prod.yaml`: contexto de build do serviço `web` alterado para `..` com `dockerfile: apps/web/Dockerfile` (alinhado a `api` e `worker`, filtrado pelo `.dockerignore` raiz).
2. `apps/web/Dockerfile`:
   - Multi-stage com bases fixadas por digest (`uv:0.13.5`, `node:22.15.0-bookworm-slim@sha256:557e52a0fcb928ee113df7e1fb5d4f60c1341dbda53f55e3d815ca10807efdce` — publicada em 2025-04-28, > 7 dias conforme ADR-0007 — e `python:3.13.11-slim-bookworm`).
   - Estágio `builder` em `/repo` com `libpq5`, `uv`, `node`/`npm` e workspace mínimo (`uv sync --frozen --no-dev --no-editable --package training-api --package training-observability`).
   - `WORKDIR /repo/apps/web` preservando `repoRoot = ../..` em `scripts/check-openapi.mjs`; executa `UV_FROZEN=1 UV_NO_SYNC=1 npm run build` (disparando `prebuild` real + `next build`).
   - Estágio `runtime` em `node:22.15.0-bookworm-slim` (mesma ABI glibc do `builder`), sem `npm`/`npx`/`corepack`/`yarn`/`uv`/`python`/`gcc`, `USER node` (UID 1000), copiando `/repo/apps/web/.next/standalone` → `/app`, `.next/static` → `/app/.next/static`, `public` → `/app/public`, `CMD ["node", "server.js"]`.
3. Correções preventivas descobertas durante o diagnóstico e aplicadas sem reconstruir `api`/`worker`:
   - `apps/api/Dockerfile`: adicionados `libpq5` no estágio `runtime` e `--package training-observability` no `uv sync`.
   - `apps/worker/Dockerfile`: adicionado `libpq5` no estágio `runtime`.

## Histórico de evidências preservadas

| Arquivo | Status | Resumo |
| --- | --- | --- |
| `evidencias/T-033/build-web-standalone.txt` | `Falhou` | Build inicial pré-correção ST-01: `spawnSync uv ENOENT` no `prebuild`. |
| `evidencias/T-033/build-web-st01.txt` | `Falhou` | Após mover `builder` para o monorepo: `ImportError: no pq wrapper available` (`libpq5` ausente). |
| `evidencias/T-033/build-web-st01-r2.txt` | `Falhou` | Após adicionar `libpq5`: `ModuleNotFoundError: No module named 'training_observability'`. |
| `evidencias/T-033/build-web-st01-r3.txt` | `Passou` | Build completo + `prebuild` real (`OpenAPI e src/api/schema.d.ts conferidos com a apps/api.`) + auditoria de camada + prova HTTP em runtime. |

## Resultado da prova final (`build-web-st01-r3.txt`)

- **Prebuild real**: `OpenAPI e src/api/schema.d.ts conferidos com a apps/api.` (exit 0).
- **Next.js standalone**: `Next.js 16.4.6 (Turbopack)`, `/app/server.js`, `/app/.next/static`, `/app/public` presentes.
- **Imagem**: `ghcr.io/caiquesbrito/training-system/web:t033-local-test` (`sha256:49470f99cdca2e081b048018f6fcef006d36fcf3731bcd594219f013764eb973`, 418 MB, `USER node`, `UID 1000`).
- **Auditoria da camada final (`DEP-IMG-001`)**: `LAYER_AUDIT_OK` (sem `.env`, `.git`, `governanca`, `evals`, testes, `gcc`, `g++`, `make`, `uv`, `npm`, `npx`, `python`).
- **Runtime endurecido** (`--read-only --tmpfs /tmp:size=64m --cap-drop ALL --security-opt no-new-privileges:true`):
  - `GET /` → `200`, `Content-Security-Policy` presente e sem `unsafe-eval`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `X-Content-Type-Options: nosniff`.
  - `GET /_next/static/chunks/00zktv-ky4fc2.css` → `200` (`8381` bytes, `text/css; charset=UTF-8`).
  - `RUNTIME_HTTP_AND_ASSETS_OK`.

## Pendências

- B2 e B3 em `evidencias/T-033/proposta-ajuste-casos.md` seguem intactos aguardando autorização humana/G3 antes da prova final completa (`uv run pytest infra/tests`).
