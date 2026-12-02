# Resumo da prova da jornada de produção — T-035 (R4)

Data: 2026-12-02
Commit base: `003855a` (`build(infra): modelos instalados do lock com hashes; restauração mais segura e coleções com @`)
Etiqueta de imagens: `T035_IMAGE_TAG=t033-local-test`
- `api:t033-local-test`: `4d9fdf69d73a` (`6.95GB`)
- `worker:t033-local-test`: `c295d192e59a` (`4.61GB`)
- `web:t033-local-test`: `39e683e3cad9` (`422MB`)
- `backup:t033-local-test`: `ed3a43d8a92f` (`451MB`)

Integridade do teste congelado G3:
- `infra/tests/test_dep_jornada_prod.py` — `sha256`: `d12cfd7b0b00abd1c404ea94e6fbb50de9642780bf212d91765075a162848440` (inalterado).

## 1. Status por requisito nesta execução (R4)

| Requisito | Status | Observação |
| --- | --- | --- |
| `DEP-PRX-001` | **Passou** | Caddy com CA interna (`CADDY_TLS=internal`), redirecionamento HTTP→HTTPS (`301`/`308`), HSTS (`max-age=31536000`), roteamento `/api/*` e `/`, SSE em `/api/chat` entregue incrementalmente sem compressão (`first_progress_to_final_s = 67.8185s`, E1 em `0.0331s` → final em `67.8517s`). |
| `DEP-RUN-001` | **Passou** | Runbook `docs/operacao/deploy.md` aprovado nos testes estáticos (`pytest-runbook.txt`), jornada completa pelo Caddy aprovada (cadastro, login `__Host-training_session`, upload, ingestão `worker` até `pronto`, chat SSE E1–E12 `status='ok'`, linhagem de turno e item) e RTO real preenchido na seção 7.5 (`24.26 s`). |
| `DEP-BKP-001` | **Passou** | Backup cifrado `age` (`backup.sh`, `0.34 s`, incluindo coleção `gemini-embedding-2@3072@fmt-v1`), auditoria em `/backup:ro` (`.age` sem texto claro + `manifest.json` com `encryption: "age"`), restauração em pilha nova limpa (`restaurar.sh`, `0.38 s`, RTO total `24.26 s`) e verificação pós-restauração (login, documento pronto e linhagem do turno preservados). |

Resultado do pytest (`jornada-pytest.txt`): **`1 passed in 140.81s (0:02:20)`**.

## 2. Evidência de streaming SSE incremental (`sse-timings.json`)

- `E1` (seq 1): `t_rel_s = 0.0331s`
- `E2`/`E3` (seq 2–3): `t_rel_s = 13.3865s` (`+13.3534s`)
- `E4` (seq 4): `t_rel_s = 22.4499s` (`+9.0633s`)
- `E5` (seq 5): `t_rel_s = 31.8356s` (`+9.3856s`)
- `E6` (seq 6): `t_rel_s = 38.6726s` (`+6.8371s`)
- `E7` (seq 7, reranker BGE): `t_rel_s = 38.6902s` (`+0.0176s`)
- `E8`–`E12` + `final` (`status="ok"`): `t_rel_s = 67.8517s` (`+29.1614s`)
- **`first_progress_to_final_s`**: `67.8185s` (limite mínimo do teste: `0.50s`).

## 3. RTO real cronometrado (`docker-events.jsonl`, pilha B `jornada-dst`)

| Etapa | Duração |
| --- | --- |
| Backup cifrado `age` na pilha A (`backup.sh`, `exit=0`) | `0.34 s` |
| Subida de `app-postgres` + `qdrant` na pilha B (`start` → `healthy`) | `5.03 s` |
| Restauração cifrada na pilha B (`restaurar.sh`, `exit=0`) | `0.38 s` |
| Migração e checagem de privilégios na pilha B (`migrate`, `exit=0`) | `0.80 s` |
| Subida de `api`, `worker`, `web` e `caddy` após `restaurar.sh` (`die` → `caddy` `healthy`) | `18.04 s` |
| **RTO total medido (`app-postgres`/`qdrant` `start` → `caddy` `healthy`)** | **`24.26 s`** |

## 4. Picos de memória observados na R4 (`docker-stats.jsonl`, 177 amostras)

| Serviço | Pico R4 | Limite (`compose.prod.yaml`) | % do limite |
| --- | --- | --- | --- |
| `api` (com reranker BGE em E7) | `1.98 GiB` (`2024.45 MiB`) | `4 GiB` | `49.42%` |
| `worker` | `483.20 MiB` | `5 GiB` | `9.44%` |
| `web` | `94.82 MiB` | `512 MiB` | `18.52%` |
| `caddy` | `53.14 MiB` | `256 MiB` | `20.76%` |
| `app-postgres` | `70.37 MiB` | `2 GiB` | `3.44%` |
| `qdrant` (pico durante restauração pilha B) | `254.90 MiB` | `2 GiB` | `12.45%` |

Soma dos picos R4: ~`2.91 GiB` frente aos `16 GiB` da VM mínima (todos bem abaixo do alerta de 85% da ADR-0019).

## 5. Arquivos de evidência preservados

- **R4 (atual — aprovada fim a fim)**: `jornada-pytest.txt`, `sse-timings.json`, `docker-stats.jsonl`, `docker-events.jsonl`, `pytest-runbook.txt`, `resumo-prova-jornada.md`.
- **R3 (preservada — falhou no `backup.sh` por `@` na coleção)**: `r3-jornada-pytest.txt`, `r3-sse-timings.json`, `r3-docker-stats.jsonl`, `r3-docker-events.jsonl`, `r3-pytest-runbook.txt`, `r3-resumo-prova-jornada.md`.
- **R2 (preservada — `erro_interno` no `worker`)**: `r2-jornada-pytest.txt`, `r2-docker-stats.jsonl`, `r2-docker-events.jsonl`, `r2-pytest-runbook.txt`, `r2-resumo-prova-jornada.md`, `caddy-logs-r2.txt`, `r2-pre-ajuste-jornada-pytest.txt`.
- **R1 (preservada — Gemini `503` em E4)**: `r1-jornada-pytest.txt`, `r1-sse-timings.json`, `r1-docker-stats.jsonl`, `r1-docker-events.jsonl`, `r1-pytest-runbook.txt`, `r1-resumo-prova-jornada.md`.
