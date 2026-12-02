# Resumo da prova da jornada de produção — T-035 (2026-12-02)

## Contexto da execução

- **Comando**: `T035_IMAGE_TAG=t033-local-test T035_SSE_TIMINGS_OUT=... uv run pytest infra/tests/test_dep_jornada_prod.py -k test_jornada_completa_producao_caddy_sse_linhagem_backup_e_restauracao -vv -rs`
- **Imagens locais (`t033-local-test`)**:
  - `api`: `97ecd131c962`
  - `worker`: `49f22949e8dd`
  - `web`: `df306ce60b33`
  - `backup`: `bf7c0977705c`
- **Ajuste autorizado pré-execução**: troca de `@example.invalid` para `@example.com` em `infra/tests/test_dep_jornada_prod.py:348` (`msg_cca76fbb8096`; diff e hashes em `alteracao-caso-email.txt`; execução anterior preservada em `jornada-pytest-r1-email-422.txt`).
- **Execução única**: sem retry, sem dublê no produto.

## Etapas observadas através do Caddy

| Etapa | Resultado | Evidência |
| --- | --- | --- |
| Subida ordenada (`app-postgres`, `qdrant` → `migrate` → `api`, `worker` → `web` → `caddy`) | **Passou** | `jornada-pytest.txt`, `docker-events.jsonl` |
| Redirecionamento HTTP → HTTPS e `GET /` HTTPS com CA interna + HSTS `max-age=31536000` | **Passou** | `jornada-pytest.txt` |
| Cadastro (`POST /api/auth/register` = `201`), Login (`POST /api/auth/login` = `200`, cookie `__Host-training_session` + `csrf_token`), `GET /api/users/me` (`200`) | **Passou** | `jornada-pytest.txt` |
| Upload de documento real (`POST /api/documents` = `202`) e ingestão pelo `worker` com Gemini real até `estado == "pronto"` + `document_version_id` | **Passou** | `jornada-pytest.txt` |
| Chat SSE sem buffer pelo Caddy (`POST /api/chat` = `200`, `text/event-stream`, sem `Content-Encoding`) | **Passou no streaming incremental** (`first_progress_to_final_s = 16.0379s`: E1 em `0.0417s`, E2 em `3.2296s`, E3 em `7.7686s`, E4 em `16.0712s`, E12 em `16.0796s`, final em `16.0797s`) | `sse-timings.json`, `jornada-pytest.txt` |
| Conclusão do turno de chat (`status == "ok"`) e consulta de linhagem de itens | **Falhou por indisponibilidade externa do provedor Gemini** (`api-1 | Falha de chat categoria=provider http_status=503`; `status: "erro"`, `chat_turn_id: 3e31a85f7afb432281ad0c853a9d4557`) | `jornada-pytest.txt` (linhas 258–280) |
| Backup e restauração em pilha nova dentro da jornada + cronometragem de RTO | **Não alcançado / Bloqueado** pela falha externa HTTP 503 anterior (sem retry) | `jornada-pytest.txt` |

## Picos reais de memória (`docker-stats.jsonl`)

| Serviço | Pico medido | Limite (`compose.prod.yaml`) | % do limite | Amostras |
| --- | --- | --- | --- | --- |
| `api` | `390.7 MiB` | `4 GiB` | `9.54%` | 10 |
| `worker` | `785.1 MiB` | `5 GiB` | `15.33%` | 10 |
| `web` | `36.23 MiB` | `512 MiB` | `7.08%` | 9 |
| `caddy` | `17.66 MiB` | `256 MiB` | `6.90%` | 7 |
| `app-postgres` | `48.93 MiB` | `2 GiB` | `2.39%` | 12 |
| `qdrant` | `72.61 MiB` | `2 GiB` | `3.55%` | 12 |

## Status sugerido por requisito da T-035

- **DEP-PRX-001**: **Passou** (redirecionamento HTTP→HTTPS, TLS com CA interna, HSTS `max-age=31536000` e SSE incremental sem buffer comprovado por `16.0379s` entre E1 e final em `sse-timings.json`).
- **DEP-RUN-001**: **Falhou / Bloqueado por provedor externo** (runbook completo em `docs/operacao/deploy.md` com comandos reais e medições de memória; jornada real provou subida, auth `__Host-`, upload, ingestão real e streaming SSE até E4, mas o turno de chat recebeu `http_status=503` do provedor Gemini, impedindo concluir E5–E12 e cronometrar o RTO da restauração).
- **DEP-BKP-001** (na jornada T-035): **Não executado / Bloqueado** pela interrupção da jornada em E4 (`http_status=503` externo); o backup/restauração isolado permanece provado na T-033.
