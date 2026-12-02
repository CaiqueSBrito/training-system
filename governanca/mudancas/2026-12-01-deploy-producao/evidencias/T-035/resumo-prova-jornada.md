# Resumo da prova da jornada de produção — T-035 (R3)

Data: 2026-12-02
Commit base: `393f536` (`build(infra): estágio de modelos separado nas imagens de api e worker`, incluindo `6e8aede` com `opentelemetry-api` no `worker`)
Etiqueta de imagens: `T035_IMAGE_TAG=t033-local-test`
- `api:t033-local-test`: `60334af0e796` (`6.95GB`)
- `worker:t033-local-test`: `89aa21899505` (`4.61GB`)
- `web:t033-local-test`: `39e683e3cad9` (`422MB`)
- `backup:t033-local-test`: `7b70cc336c3d` (`451MB`)

Integridade do teste congelado G3:
- `infra/tests/test_dep_jornada_prod.py` — `sha256`: `d12cfd7b0b00abd1c404ea94e6fbb50de9642780bf212d91765075a162848440` (inalterado).

## 1. Status por requisito nesta execução (R3)

| Requisito | Status | Observação |
| --- | --- | --- |
| `DEP-PRX-001` | **Passou** | Caddy com CA interna (`CADDY_TLS=internal`), redirecionamento HTTP→HTTPS (`301`/`308`), HSTS (`max-age=31536000`), roteamento `/api/*` e `/`, SSE em `/api/chat` entregue incrementalmente sem compressão (`first_progress_to_final_s = 76.6855s`, E1 em `0.0403s` → final em `76.7258s`). |
| `DEP-RUN-001` | **Bloqueado** (RTO pendente) | Runbook `docs/operacao/deploy.md` aprovado nos testes estáticos (`pytest-runbook.txt`) e toda a jornada de aplicação pelo Caddy passou (cadastro, login `__Host-training_session`, upload, ingestão `worker` até `pronto`, chat SSE E1–E12 `status='ok'`, linhagem de turno e item); apenas o RTO da seção 7.5 ficou bloqueado pela falha do `backup.sh`. |
| `DEP-BKP-001` | **Falhou** | Passo 7 (`backup`) falhou com código `1`: `ERRO: nome de coleção inválido no Qdrant: gemini-embedding-2@3072@fmt-v1`. |

## 2. Causa raiz da falha no passo 7 (`backup`)

- Em `infra/backup/backup.sh` (linha 77) e `infra/backup/restaurar.sh` (linha 79), a validação de nome de coleção do Qdrant exige `^[A-Za-z0-9_-]+$`.
- A coleção real criada pela aplicação (`EMBEDDING_MODEL=gemini-embedding-2`, `EMBEDDING_DIM=3072`, `EMBEDDING_FORMAT_VERSION=fmt-v1`) tem o nome `gemini-embedding-2@3072@fmt-v1`, contendo `@`.
- O contêiner `backup` abortou imediatamente (`exit=1`) antes de gerar o snapshot cifrado `age`, impedindo a execução da auditoria `.age` e da restauração na pilha B (`jornada-dst`) para medição do RTO.
- Nenhum retry manual, contorno ou dublê foi aplicado; `infra/` não foi alterado por esta tarefa.

## 3. Evidência de streaming SSE incremental (`sse-timings.json`)

- `E1` (seq 1): `t_rel_s = 0.0403s`
- `E2`/`E3` (seq 2–3): `t_rel_s = 17.0010s` (`+16.9606s`)
- `E4` (seq 4): `t_rel_s = 30.0241s` (`+13.0231s`)
- `E5` (seq 5): `t_rel_s = 46.0810s` (`+16.0568s`)
- `E6` (seq 6): `t_rel_s = 53.2330s` (`+7.1521s`)
- `E7` (seq 7, reranker BGE): `t_rel_s = 53.2479s` (`+0.0148s`)
- `E8`–`E12` + `final` (`status="ok"`): `t_rel_s = 76.7258s` (`+23.4778s`)
- **`first_progress_to_final_s`**: `76.6855s` (limite mínimo do teste: `0.50s`).

## 4. Picos de memória observados na R3 (`docker-stats.jsonl`, 168 amostras)

| Serviço | Pico R3 | Limite (`compose.prod.yaml`) | % do limite |
| --- | --- | --- | --- |
| `api` (com reranker BGE em E7) | `2.35 GiB` (`2406.40 MiB`) | `4 GiB` | `58.75%` |
| `worker` (ingestão completa) | `589.70 MiB` | `5 GiB` | `11.52%` |
| `web` | `107.50 MiB` | `512 MiB` | `20.99%` |
| `caddy` | `51.68 MiB` | `256 MiB` | `20.19%` |
| `app-postgres` | `69.02 MiB` | `2 GiB` | `3.37%` |
| `qdrant` | `98.64 MiB` | `2 GiB` | `4.82%` |

Soma dos picos R3: ~`3.25 GiB` frente aos `16 GiB` da VM mínima (todos abaixo do alerta de 85% da ADR-0019).

## 5. Arquivos de evidência preservados

- **R3 (atual)**: `jornada-pytest.txt`, `sse-timings.json`, `docker-stats.jsonl`, `docker-events.jsonl`, `pytest-runbook.txt`, `resumo-prova-jornada.md`.
- **R2 (preservada, `erro_interno` no `worker`)**: `r2-jornada-pytest.txt`, `r2-docker-stats.jsonl`, `r2-docker-events.jsonl`, `r2-pytest-runbook.txt`, `r2-resumo-prova-jornada.md`, `caddy-logs-r2.txt`, `r2-pre-ajuste-jornada-pytest.txt`.
- **R1 (preservada, Gemini `503` em E4)**: `r1-jornada-pytest.txt`, `r1-sse-timings.json`, `r1-docker-stats.jsonl`, `r1-docker-events.jsonl`, `r1-pytest-runbook.txt`, `r1-resumo-prova-jornada.md`.
