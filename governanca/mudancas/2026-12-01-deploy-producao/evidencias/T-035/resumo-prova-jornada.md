# Resumo da prova da jornada de produção — T-035 R2 (2026-12-02)

## Contexto da execução R2 (`89bea71`)

- **Imagens locais (`t033-local-test`, R2 PyTorch CPU)**:
  - `api`: `e5461dea76e5` (`6.95GB`)
  - `worker`: `a330cf6ebca3` (`4.58GB`)
  - `web`: `39e683e3cad9` (`422MB`)
  - `backup`: `7b70cc336c3d` (`451MB`)
- **Ajuste autorizado no caso congelado** (`msg_7b25e94b51bf`): alinhamento do harness de backup/auditoria/restauração em `infra/tests/test_dep_jornada_prod.py` ao contrato R2 (`age-keygen` efêmero, artefatos `.age` `0700`/`0600`, decifragem sem pipe, `restaurar.sh` com `BACKUP_AGE_IDENTITY` e `PGUSER`/`PGPASSWORD` do migrator; nenhuma asserção removida). Diff e hashes registrados em `alteracao-caso-r2.txt` (`sha256` novo: `d12cfd7b0b00abd1c404ea94e6fbb50de9642780bf212d91765075a162848440`).
- **Execução única pós-ajuste**: `T035_IMAGE_TAG=t033-local-test T035_SSE_TIMINGS_OUT=... uv run pytest infra/tests/test_dep_jornada_prod.py -k test_jornada_completa_producao_caddy_sse_linhagem_backup_e_restauracao -vv -rs` (saída em `jornada-pytest.txt`; execução R1 preservada em `r1-*` e execução pré-ajuste em `r2-pre-ajuste-jornada-pytest.txt`). Sem retry manual nem dublê.

## Resultado observado na R2

| Etapa | Resultado | Evidência |
| --- | --- | --- |
| `age-keygen` efêmero no contêiner `backup` | **Passou** | `jornada-pytest.txt` |
| Subida ordenada R2 (`app-postgres` 4 papéis, `qdrant` com `QDRANT_API_KEY`, `migrate`, `api`, `worker`, `web`, `caddy`) | **Passou** | `jornada-pytest.txt`, `docker-events.jsonl` |
| Redirecionamento HTTP → HTTPS e `GET /` HTTPS com CA interna + HSTS `max-age=31536000` | **Passou** | `jornada-pytest.txt` |
| Cadastro (`201`), Login (`200`, cookie `__Host-training_session` + `csrf_token`), `GET /api/users/me` (`200`) | **Passou** | `jornada-pytest.txt` |
| Upload de documento real (`POST /api/documents` = `202 Accepted`) | **Passou** | `jornada-pytest.txt` |
| Ingestão pelo `worker` R2 até `estado == "pronto"` | **Falhou** em ~5,5 s com `estado='falhou', motivo='erro_interno'` (`pedido_id=04edfebe-89bc-4416-bd82-83473ddd8fe3`; reproduzido também na tentativa pré-ajuste em 6,2 s) | `jornada-pytest.txt` (linhas 192–198), `r2-pre-ajuste-jornada-pytest.txt` |
| Chat SSE sem buffer, linhagem, backup cifrado `age` e restauração com cronometragem de RTO | **Não alcançado / Bloqueado** pela falha `erro_interno` do `worker` R2 (na R1, o SSE sem buffer já havia sido comprovado com `first_progress_to_final_s = 16.0379s` em `r1-sse-timings.json`) | `jornada-pytest.txt`, `r1-sse-timings.json` |

> **Nota diagnóstica**: o coletor externo de logs usou dois `--filter name=` no Docker CLI (semântica OR), capturando logs do `caddy` (renomeado para `caddy-logs-r2.txt`). A falha `erro_interno` no `worker` R2 (que não ocorria na R1) aponta para regressão ou incompatibilidade na imagem R2 do `worker` (ex.: ambiente PyTorch CPU / Docling / `QDRANT_API_KEY` / permissão `read_only` no contêiner) e exige diagnóstico dedicado antes de repetir a jornada.

## Picos reais de memória (`docker-stats.jsonl`, R2 PyTorch CPU)

| Serviço | Pico R2 (PyTorch CPU) | Limite (`compose.prod.yaml`) | % do limite | Amostras |
| --- | --- | --- | --- | --- |
| `api` | `215.5 MiB` | `4 GiB` | `5.26%` | 5 |
| `worker` | `618.6 MiB` | `5 GiB` | `12.08%` | 5 |
| `web` | `94.99 MiB` | `512 MiB` | `18.55%` | 4 |
| `caddy` | `49.49 MiB` | `256 MiB` | `19.33%` | 2 |
| `app-postgres` | `54.41 MiB` | `2 GiB` | `2.66%` | 7 |
| `qdrant` | `98.13 MiB` | `2 GiB` | `4.79%` | 7 |

## Status por requisito da T-035

- **DEP-PRX-001**: **Passou** (HTTP→HTTPS, TLS interno, HSTS `max-age=31536000` em R1 e R2; SSE incremental sem buffer comprovado por `16.0379s` em `r1-sse-timings.json`).
- **DEP-RUN-001**: **Falhou** na prova R2 (`worker` devolveu `estado='falhou', motivo='erro_interno'` na ingestão; runbook `docs/operacao/deploy.md` atualizado integralmente para os artefatos R2 e com medições reais de memória, mas RTO segue bloqueado sem cronometragem).
- **DEP-BKP-001** (na jornada T-035): **Não executado / Bloqueado** pela falha anterior do `worker` R2 (backup cifrado `age` e restauração isolados permanecem provados na T-033 R2).
