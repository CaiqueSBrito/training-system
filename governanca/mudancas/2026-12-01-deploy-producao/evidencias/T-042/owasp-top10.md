# T-042: OWASP Top 10 2025 review (web application and API)

Reviewer: subagent `security-reviewer` (role `seguranca-llm`, provider anthropic). Read-only, current HEAD, 2026-12-03. I did not read `.env`, did not run tests or containers, did not call providers and did not edit code.

**Scope I read:** `apps/api/src/training_api/{app,auth,csrf,browser,limits,document_routes,chat_routes}.py`, `packages/lineage/src/training_lineage/{chat,documentos,repository,tables}.py` and migrations (owner filtering), `packages/ingestion/src/training_ingestion/core.py`, `apps/web/next.config.ts`, `apps/web/src/**` (fetch calls and sinks), `infra/Caddyfile`, `infra/compose.prod.yaml`, the Dockerfiles for api, worker, web and backup, `.github/workflows/ci.yml`, `pyproject.toml` and `apps/web/.npmrc`. I also searched all application code under `apps/` and `packages/*/src` for log calls and raw SQL.

**Already-registered risks, not repeated here:** N1/R7-1, I1/I2, B11 (CSP with `unsafe-inline`), axe limits, the UID 70 check, and 408 outside the upload quota. I found no regression of the findings fixed in earlier reviews (T-019 to T-037 and T-033 r1–r4).

## Findings

### OT-1: No security event logging and no access log
- **Severity:** Medium. **OWASP:** A09:2025 Security Logging & Alerting Failures.
- **Where:**
  - `infra/compose.prod.yaml:152`: `--no-access-log` in the api command.
  - `infra/Caddyfile:17-50`: the site block has no `log` directive, and Caddy writes no access log by default.
  - `apps/api/src/training_api/app.py:105-128` (login), `csrf.py:22-33` (403 for CSRF), `browser.py:18-27` (403 for origin) and `limits.py` (429 and lockouts): none of these writes any log line.
  - The only logs in the application code are `log.warning` calls that record the exception category (`chat_routes.py:90,98,147,169`, `document_routes.py:150`, `chat_execution.py:128,156`, `worker/jobs.py:130,175`).
- **How it could be exploited:** someone tries credential stuffing across many accounts, CSRF attempts, or repeated 403 and 429 responses. No log is written at the edge, in the API, or about the authentication decision, so the operator cannot detect it, investigate it afterwards, or set alerts. Hiding personal data and secrets in the existing logs works (categories only, `hide_parameters=True`). What is missing is the event record itself.
- **Fix:**
  1. Add structured security events with no personal data:
     - login success and failure, keyed by `attempt_key` (HMAC) and the network from `origin_key`, never the e-mail address;
     - lockout and 429;
     - CSRF and origin refusals;
     - password change and logout.
  2. Turn on `log` in Caddy with a `filter` that removes `Cookie`, `Set-Cookie`, `X-CSRF-Token` and `X-File-Name`.
  3. Write down at least one alert threshold in the runbook.
- **Owner role:** backend (API) together with devops/observability (Caddy and runbook).

### OT-2: No dependency vulnerability scanning, and the npm date cutoff is fixed
- **Severity:** Low. **OWASP:** A03:2025 Software Supply Chain Failures.
- **Where:**
  - `.github/` contains only `workflows/ci.yml`, with no `dependabot.yml`.
  - `ci.yml` runs no `pip-audit`, `npm audit`, `osv-scanner` or image scan (Trivy or Grype).
  - `apps/web/.npmrc:3`: `before=2026-11-24` is a fixed date.
  - In contrast, `pyproject.toml:8` uses a rolling 7-day window (`exclude-newer = "7 days"`).
- **How it could be exploited:** a CVE published against a pinned version (Next, fastapi-users, Docling, the base images) goes unnoticed. The fixed npm date also means a security patch never gets in until someone bumps the date by hand. [INFERENCE] I did not check any specific CVE against the current versions, because I made no network calls.
- **Fix:**
  - Add a CI job with `pip-audit` or `osv-scanner` over `uv.lock` and `package-lock.json`, plus an image scan.
  - Turn on Dependabot or Renovate while keeping the waiting period.
  - Replace the fixed `before=` with a rolling equivalent, or put a date bump on a recurring schedule.
- **Owner role:** devops.

### OT-3: Deployment uses mutable tags, with no signature or provenance, and `build:` stays in the production compose
- **Severity:** Low. **OWASP:** A08:2025 Software or Data Integrity Failures.
- **Where:**
  - `ci.yml` (publish-ghcr job, `tags:` block) publishes `:${{ github.sha }}` and `:latest`, with no `provenance`, `sbom` or signature (cosign or attestation).
  - In `infra/compose.prod.yaml`, the migrate (≈117-120), api (≈135-138), worker and web services use `image: …:${IMAGE_TAG}` with no digest, alongside `build:`.
- **How it could be exploited:** anyone with write access to the GHCR package, for example through a leaked token, can repoint the tag. The VM then pulls a different image with no verification. Also, with `build:` present and the default `pull_policy`, a failed pull or a missing image makes Compose build the image locally from the VM's working tree, which may not be the code CI reviewed. [INFERENCE] This depends on the operator's command and on the Compose version. I did not run it.
- **Fix:**
  - Publish with `provenance: true` and `sbom: true`, and sign the images.
  - Deploy by `@sha256:` digest, or set `pull_policy: always` and remove `build:` from the production compose (or move it to a development override).
- **Owner role:** devops.

### OT-4: Defense-in-depth gaps at the edge
- **Severity:** Informational. **OWASP:** A02:2025 Security Misconfiguration.
- **Where:**
  - `infra/Caddyfile:21`: HSTS has no `includeSubDomains`.
  - `infra/Caddyfile:29-30`: `/openapi.json` is blocked only at the edge, while the API still serves the schema because `openapi_url` is not turned off (`app.py:78-80`). The api healthcheck depends on that endpoint (`compose.prod.yaml`, api healthcheck).
  - `/docs` and `/redoc` are turned off by `API_DOCS_ENABLED=false`.
- **How it could be exploited:** none confirmed. Path variants such as case changes, a trailing slash or `//` either lead to a 404 in Starlette or are normalized by Caddy. [INFERENCE] I did not test this.
- **Fix:**
  - Set `openapi_url=None` when `docs_enabled` is false, and switch the healthcheck to a dedicated `/healthz`.
  - Consider `includeSubDomains` once the domain is final.
- **Owner role:** backend and devops.

## Coverage table (OWASP Top 10 2025)

| Item | Status | Evidence / reason |
|---|---|---|
| A01 Broken Access Control (includes SSRF) | Passed | Every route depends on `current_owner_id` or `current_user` (`document_routes.py:110,172,176`; `chat_routes.py` for chat, items and turns). The repositories filter by `owner_id` (`documentos.py:63-82`, `repository.py:56-87`, `chat.py:43-48,262-279`). The schema adds composite foreign keys with `owner_id` (migration `0004_chat.py:18-21,62,94`). Each new turn's `session_id` is bound to its owner (`chat_routes.py:65-66`) and is only read back filtered by owner. SSRF: users cannot supply any URL. Docling runs with `enable_remote_services=False` and only PDF, DOCX and MD (`core.py:89-93`). |
| A02 Security Misconfiguration | Passed with notes | Cookie `__Host-` with Secure (`auth.py`, `API_COOKIE_SECURE=true`), docs off, OpenAPI blocked at the edge, CSP, `frame-ancestors 'none'`, XFO, Referrer-Policy (`next.config.ts:12-21`), nosniff and `-Server` set by Caddy. Containers run `read_only` with `cap_drop: ALL` and `no-new-privileges`. Only ports 80 and 443 are published, and Langfuse has no public port. CORS is not configured because everything is same-origin. Details in OT-4; B11 is already registered. |
| A03 Software Supply Chain Failures | Failed (Low) | Locks with hashes (`uv sync --frozen`, `--require-hashes` in the models stage), base images and actions pinned by SHA, and a waiting period for Python packages. Missing SCA and a rolling npm cutoff (OT-2). |
| A04 Cryptographic Failures | Passed | HMAC-SHA256 for CSRF using its own secret (`auth.py` `session_csrf`), constant-time comparison (`csrf.py:27-32`), tokens stored as hashes (`HashedDatabaseStrategy`), attempt keys via HMAC (`limits.py:18-19`), TLS through ACME, and backups encrypted with age. |
| A05 Injection | Passed | SQL: SQLAlchemy Core with parameters. The only raw SQL with `text()` in application code is parameterized (`limits.py:36-52`, `documentos.py:61-66`); the f-strings with `text()` appear only in tests. Commands: the backup scripts validate collection names and use `@uri` (re-evaluation r4). Paths: the file name is ASCII-only, strictly percent-encoded and normalized (`document_routes.py:120-126`). Headers: SSE frames are written with `json.dumps(ensure_ascii=True)` (`chat_routes.py:24`). XSS: `dangerouslySetInnerHTML` is banned by lint, and text is rendered as text. |
| A06 Insecure Design | Passed | Per-owner quotas and concurrency for uploads (`document_routes.py:127-135`) and chat (`ChatWorkers.acquire`), a password-hashing budget, a maximum body size at the edge and in the stream. The equity risk N1/R7-1 is already registered. |
| A07 Authentication Failures | Passed | Origin and Sec-Fetch-Site check on register, login and CSRF recovery (`browser.py:18-27`). Login and registration rate limits by IP /32 or /64 and by account (`limits.py:22-33`). The password change revalidates the session under lock and revokes every token (`app.py:153-228`). Sessions have an idle limit and a maximum lifetime (`limits.py:45-50`). `--forwarded-allow-ips` trusts only the Caddy IP (`compose.prod.yaml:149,347`). |
| A08 Software or Data Integrity Failures | Failed (Low) | CI runs with `permissions: {}`, minimal per job; it only publishes on `push` to `main` after all gates pass. The GHA cache is isolated per branch. Missing digest-based deployment and signing (OT-3). |
| A09 Security Logging & Alerting Failures | Failed (Medium) | Logs leave out personal data and secrets (exception categories only, `hide_parameters=True`), but there are no security events and no access log (OT-1). |
| A10 Mishandling of Exceptional Conditions | Passed | Generic error bodies with no driver message (`document_routes.py:147-151`, `chat_routes.py:88-99`), the SSE stream closes with a final `erro` frame, the lifespan does not fall back to a substitute chat (503), and the backup scripts fail closed (re-evaluation r4). |

**Summary:** 4 findings: 0 Critical, 0 High, 1 Medium (OT-1), 2 Low (OT-2, OT-3), 1 Informational (OT-4). Access control by owner, CSRF, cookies and injection held up across every route I reviewed.