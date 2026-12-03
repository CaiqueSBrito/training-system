# Revisão `google` — ADR-0021 e emenda (item 6) da ADR-0020

Revisor: `google` (worker Orca `task_bb8ab6d895b4`, dispatch `ctx_80d75e6689b2`) | Data: 2026-12-03  
Commit revisado: `389738b` (`docs/adr/0021-riscos-aceitos-owasp.md`, `docs/adr/0020-papeis-banco.md`, `docs/README.md`; autor `anthropic`).  
Referências conferidas: `governanca/mudancas/2026-12-01-deploy-producao/evidencias/T-042/consolidado.md`, `tarefas/T-044.md`, `infra/compose.prod.yaml`, `packages/lineage/src/training_lineage/tables.py` e `packages/lineage/src/training_lineage/migrations/versions/0008_document_request.py`.  
Escopo: revisão estática somente leitura (sem testes, sem commit e sem editar outros arquivos).

## Veredito

- **`docs/adr/0021-riscos-aceitos-owasp.md`:** **Aprovada** (sem achados).
- **`docs/adr/0020-papeis-banco.md` (emenda item 6):** **Reprovada para ajuste pontual** — 1 achado bloqueante de semântica do PostgreSQL (`DEFERRABLE INITIALLY DEFERRED` em `document_request_content_integrity` dispara só no `COMMIT`, após desligar `training.erasure` e sair do `SECURITY DEFINER`) e 1 nota operacional em §6.6.

## Achados

### 1. Bloqueante — Gatilho adiado `document_request_content_integrity` dispara no `COMMIT`, fora do `SECURITY DEFINER` e com sinal desligado (`docs/adr/0020-papeis-banco.md:122,128,143`)

Em `packages/lineage/src/training_lineage/migrations/versions/0008_document_request.py:108-109`, os gatilhos `document_request_integrity` e `document_request_content_integrity` são `DEFERRABLE INITIALLY DEFERRED`. No PostgreSQL, um gatilho `CONSTRAINT TRIGGER ... INITIALLY DEFERRED` só executa no `COMMIT` da transação — ou seja, **depois** que `erase_document`/`erase_owner` já:
1. desligaram `training.erasure` com `set_config('training.erasure', '', true)` no passo 8 (`ADR-0020:122,143`); e
2. retornaram ao chamador, fazendo `current_user` voltar a ser `training_app` (não o dono da tabela `training_migrator`).

Consequentemente, a verificação especificada em `ADR-0020:128` (*"aceitar (`RETURN NULL`) somente quando o sinal estava definido e `current_user` é o dono da tabela"*) **falharia sempre com `23514: pedido ausente`** no momento do `COMMIT`.

**Correção recomendada na ADR-0020 (§6.2/§6.3):** exigir que `erase_document` e `erase_owner` executem `SET CONSTRAINTS public.document_request_content_integrity IMMEDIATE` (ou `SET CONSTRAINTS ALL IMMEDIATE`) após o passo 5 e **antes** do passo 8 (enquanto ainda estão no contexto `SECURITY DEFINER` com `current_user = training_migrator` e `training.erasure = p_owner`), voltando a `DEFERRED` antes de retornar se necessário.

### 2. Nota operacional (não bloqueante) — Origem dos recibos mais novos na restauração de backup antigo (`docs/adr/0020-papeis-banco.md:173`)

§6.6 descreve reaplicar exclusões após restaurar um backup mais antigo que um recibo comparando com *"os recibos de `erased_at` posterior à data do backup"*. Um backup feito em `T1` não contém linhas de `erasure_receipt` inseridas em `T2 > T1`; o texto deve explicitar que os recibos posteriores à data do backup são obtidos de uma cópia/exportação mais recente de `erasure_receipt` (ou da instância/backup mais novo antes do restore), e não do próprio dump antigo restaurado.

## Conferência ponto a ponto (itens conformes)

| Critério | Evidência (`arquivo:linha`) | Status |
| --- | --- | --- |
| **ADR-0021 — fidelidade ao consolidado, mitigações e gatilhos verificáveis** | `docs/adr/0021-riscos-aceitos-owasp.md:24-65` cobre fielmente C4 (`ASVS-02`, 6.3.3) e C10 (`ASVS-07`, 12.3.1/12.3.3) de `consolidado.md:12,18`; mantém os itens como `Falhou` na cobertura (`:22,78`); vincula o aceite de C4 à entrega da T-043 antes do deploy público (`:39`); mitigações de C10 conferem com `infra/compose.prod.yaml` (`backend`, `edge` e `observability` com `internal: true`, sem porta nos bancos, `QDRANT__SERVICE__API_KEY` obrigatória, papéis ADR-0020, `read_only`/`cap_drop: ALL`); gatilhos objetivos e verificáveis (dados de terceiros ou pedido humano para C4; sair do host único para C10). | Conforme |
| **ADR-0020 §6 — proteção `SECURITY DEFINER` sem abrir `DELETE` geral** | `docs/adr/0020-papeis-banco.md:117,122-127,149-156`: `search_path = pg_catalog, public, pg_temp` com nomes qualificados por `public.`, dono `training_migrator`, sem SQL dinâmico com entrada do usuário, parâmetros tipados (`text`, `uuid`) e validação de formato dos HMACs (`22023`), `set_config(..., true)` restrito à transação, gatilhos exigindo `TG_OP = 'DELETE'` por linha + `training.erasure = dono` + `current_user = relowner` (`UPDATE`/`TRUNCATE` sempre recusados), verificação obrigatória no `migrate` de que nenhuma outra função é `SECURITY DEFINER` e `EXECUTE` exclusivo do papel de execução. | Conforme |
| **ADR-0020 §6.3 — completude da cascata** | Confronto com todas as 28 tabelas em `packages/lineage/src/training_lineage/tables.py` + 4 tabelas da Procrastinate: todas as tabelas com dados do titular estão cobertas na ordem filhos → pais (passos 2–7 para 27 tabelas + `auth_attempt` e `procrastinate_jobs` em §6.5; `alembic_version` sem dado pessoal). Exclusão em bloco único por tabela resolve autorreferências de `ingestion_audit_event` e `chat_generation_call` no fim do comando (`:145`). | Conforme |
| **ADR-0020 §6.1/§6.4 — recibo sem dado pessoal** | `erasure_receipt` (`:113,116,150`) guarda apenas `receipt_id`, `scope`, `owner_hmac`, `target_hmac` (HMAC-SHA256 com rótulos `erasure-owner-v1:` / `erasure-target-v1:` calculados na aplicação sem levar a chave ao banco), `erased_at` e `counts` por tabela; tabela imutável e sem privilégio para o papel de execução. | Conforme |
| **ADR-0020 §6.5 — divisão com a aplicação (Qdrant, jobs, rotas, auditoria)** | Rotas `DELETE /documents/{id}` e `DELETE /users/me` com CSRF e reautenticação (`P0002` → 404, `55006` → 409), cancelamento prévio via `procrastinate_cancel_job_v1` + remoção de `procrastinate_jobs` após commit, dupla varredura idempotente no Qdrant (`wait=true` antes e após commit), limpeza de cookie/sessões e evento de segurança com `receipt_id` sem dado pessoal (`:164-168`). | Conforme |
