# T-032 — Reavaliação R2 (revisor `google`)

Revisor: `google` | Data: 2026-12-02 | Commit avaliado: `4922b39` | Autor das correções: `arquiteto` (`anthropic`)

**Veredito:** **Aprovado**

Todos os achados bloqueantes (2) e notas técnicas (2) da revisão R1 foram corrigidos de forma completa, coerente e respaldada por evidência de execução real na sonda em Postgres 17.11 contra o esquema real (Alembic `head = 0008`). Nenhuma contradição nova foi introduzida.

## Conferência contra os achados da R1

| Achado R1 | Correção verificada | Evidência / Referência | Status |
| --- | --- | --- | --- |
| **Bloqueante 1a** — `chat_continuation` classificada como histórico imutável (`SELECT, INSERT`), mas faz `ON CONFLICT DO UPDATE` (`chat.py:432-435`) | Movida para estado operacional (`SELECT, INSERT, UPDATE`), com nota de ausência de gatilho de imutabilidade | `docs/adr/0020-papeis-banco.md:58`; `evidencias/T-032/sonda-privilegios-pg17-r2.txt:58-63` (inserção e atualização passam; contraprova sem `UPDATE` dá `42501`) | Resolvido |
| **Bloqueante 1b** — `document_version` e `chunk` sem `UPDATE`, apesar de `SELECT … FOR UPDATE`/`FOR SHARE` (`repository.py:78,89,558,643` e gatilho `t011_audit_insert`) | Movidas para `histórico imutável bloqueado por linha` (`SELECT, INSERT, UPDATE`), com justificativa explícita e proteção mantida pelos gatilhos `*_immutable_rows` (`23514`) e ausência de `DELETE`/`TRUNCATE` (`42501`) | `docs/adr/0020-papeis-banco.md:45-53`; `evidencias/T-032/sonda-privilegios-pg17-r2.txt:24-34,52-56,65-66` | Resolvido |
| **Reforço adicional da varredura R2** — privilégios excedentes na matriz | `chat_rate_event` estreitada para `SELECT, INSERT`; `document_request_content` estreitada para `SELECT, INSERT, DELETE`; `auth_attempt` justificada por `FOR UPDATE SKIP LOCKED`; 33/33 tabelas cobertas, 0 objetos próprios do papel de execução, 0 `TRUNCATE`/`TRIGGER`/`REFERENCES`, exatamente 10 funções da Procrastinate 3.12.0 com `EXECUTE` | `docs/adr/0020-papeis-banco.md:54,61-62,68`; `evidencias/T-032/sonda-privilegios-pg17-r2.txt:7-18,43-51,67-70` | Conforme |
| **Bloqueante 2a** — contêiner `backup` sem Docker socket instruído a rodar `docker compose stop/start worker` | Orquestração separada no host (`infra/backup/backup-host.sh`, `restaurar-host.sh`, `systemd timer`, `trap` para religar `worker`); contêiner `backup` lida só com dados e sem Docker socket (rejeitado em Alternativas) | `governanca/mudancas/2026-12-01-deploy-producao/design.md:28-29,69,140-153,163-173,199` | Resolvido |
| **Bloqueante 2b** — `qdrant` ausente em `depends_on` de `backup` | `backup` agora depende de `app-postgres` e `qdrant` (`service_healthy`) | `governanca/mudancas/2026-12-01-deploy-producao/design.md:63` | Resolvido |
| **Bloqueante 2c** — `IMAGE_TAG` ausente nas variáveis de `backup` para `manifest.json` | `IMAGE_TAG` incluída nas variáveis do `backup` e na linha de interpolação obrigatória do compose | `governanca/mudancas/2026-12-01-deploy-producao/design.md:83-84,150` | Resolvido |
| **Bloqueante 2d** — caminho de restauração de full snapshot do Qdrant e limpeza de `qdrant_snapshots` | Alterado para snapshot por coleção (`POST /collections/{c}/snapshots`, download, `DELETE` em `trap`, verificação de checksum) com restauração via `POST /collections/{c}/snapshots/upload?priority=snapshot`, checagem de compatibilidade de versão secundária e `pg_restore --no-owner --no-acl --exit-on-error --single-transaction`; alternativas descartadas documentadas | `governanca/mudancas/2026-12-01-deploy-producao/design.md:147-151,155,168-175,201`; `docs/adr/0020-papeis-banco.md:112` | Resolvido |
| **Nota 1** — `21MB` decimal em `design.md` vs `21 MiB` na ADR-0019 | Corrigido para `request_body { max_size 21MiB }` | `governanca/mudancas/2026-12-01-deploy-producao/design.md:110` | Resolvido |
| **Nota 2** — `postgres:17.x-alpine` sem `curl`/`jq` para o script de backup | Imagem dedicada `ghcr.io/caiquesbrito/training-system/backup` (`infra/backup/Dockerfile`) sobre o mesmo digest de `postgres:17.x-alpine`, com `curl` e `jq` fixados por `apk`, usuário `70:70`, incluída no build de 4 imagens no CI | `governanca/mudancas/2026-12-01-deploy-producao/design.md:27,45,63,179` | Resolvido |

## Validação e escopo

- `uv run validar-governanca`: `governança OK: 10 mudança(s), 38 tarefa(s), 48 requisito(s) na spec viva` (exit 0).
- Permanece corretamente registrado como **Não executado** (escopo de T-033/T-035): jornada completa conectada como papel de execução (cenário 2 do DEP-BD-001) e execução real de backup/restauração com medição de RTO e memória.
- Nenhum achado remanescente impede o aceite da T-032 nem o prosseguimento de T-033, T-034 e T-035.
