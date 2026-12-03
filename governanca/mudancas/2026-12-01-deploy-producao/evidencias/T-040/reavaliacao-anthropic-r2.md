# Reavaliação anthropic R2 — T-040 (commit 30bf77e, autor openai)

- Revisor: anthropic (Claude Opus 5.5), somente leitura, Orca `task_557155f103e3` / `ctx_a22baf6e14e8`
- Data: 2026-12-03
- Base: `revisao-anthropic.md` (achado A1 e observações O1–O3), `git show 30bf77e`, `relatorio-r4.md`, `relatorio-r5.md`, `pytest-r4.txt`, `pytest-r5.txt`, `tarefas/T-040.md` e `docs/adr/0005-observabilidade-langfuse-otel.md`.

## Veredito

**Aprovada.** O achado A1 está resolvido. O helper agora inclui `hide_llm_invocation_parameters=True`, e um caso com `LlmAgent` real prova que `call_llm` não leva instrução, documento, resposta nem segredo. A pendência da suíte completa ficou reduzida às duas integrações com o Langfuse, que ficam **Bloqueado** por falta de ambiente. As duas falhas de CLI foram corrigidas só no harness, sem afrouxar asserções.

## Checagens

| # | Item | Status | Evidência |
| --- | --- | --- | --- |
| 1 | `hide_llm_invocation_parameters=True` no helper | Passou | `production.py:26-30`: `TraceConfig(hide_inputs=True, hide_outputs=True, hide_llm_invocation_parameters=True)`. A emenda da ADR-0005 menciona o complemento, e a decisão de 2026-12-03 está registrada na tarefa. |
| 2 | Caso com `LlmAgent` real (A1) | Passou | `test_observability_t040_llm_privacy.py`, sha256 `56a8a0f2…e2038a`, igual ao registrado em `casos_aprovados`. `LlmAgent`, `Runner` e `GoogleADKInstrumentor` são reais; só o modelo (`BaseLlm` offline) e o exportador em memória são dublês. O dublê afirma que a instrução e o documento chegam de fato ao modelo, e o teste exige `model.calls == 1`. A cadeia `chat_turn → invocation → agent_run → call_llm`, o trace único, `user.id` e `session.id` e o `chat_turn_id` na raiz também são conferidos. Em **todos** os spans, o teste exige que `llm.invocation_parameters` e as mensagens estejam ausentes, que `input.value` e `output.value` estejam ausentes ou `__REDACTED__`, e que instrução, documento, resposta e segredo não apareçam. Isso cobre exatamente a reprodução do A1. |
| 3 | Harness da CLI sem afrouxar asserções | Passou | O diff em `test_chat_integration.py` se limita a `_cli_harness` (linhas 605-636). O espião agora envolve o helper real `production_tracer_provider(env)`, recebe o ambiente lido pela CLI, troca o `shutdown` do provider entregue e chama o original. Os corpos de `test_cli_sigint_…` e `test_cli_infrastructure_error_…` estão intactos, inclusive `sorted(closed)==['engine','genai','genai','provider','qdrant']`, que continua exigindo exatamente um fechamento do provider. A CLI não voltou a importar `TracerProvider`. |
| 4 | Casos congelados intactos | Passou | O sha256 de `test_observability_t040.py` continua `ca69d54c…fb5bc`. O commit não altera nenhum outro teste. |
| 5 | Suíte completa (`pytest-r4.txt`) | Passou com 2 Bloqueado | 241 passed, 4 failed. Duas falhas são de `test_integracao_langfuse.py` (`httpx.ConnectError: [Errno 111] Connection refused`, linhas 50 e 145 do log): **Bloqueado**, porque a instância local do Langfuse não estava rodando; não são defeito desta entrega. As outras duas são os casos de CLI do item 3, corrigidos na R5. |
| 6 | Focal R5 (`pytest-r5.txt`) | Passou | 20 passed (2 de CLI, 1 de A1 e 17 da T-040). |
| 7 | Execução única desta reavaliação | Passou | O mesmo conjunto da R5 deu **20 passed in 10.55s**. |

## Situação das observações da revisão R1

- **A1**: resolvido (itens 1 e 2).
- **O1** (mascaramento ligado ao Langfuse, não ao ambiente): segue como está. Não bloqueia, porque o comportamento é mais restritivo que o exigido.
- **O2** (evidência parcial): parcialmente resolvido. Há execução completa (`pytest-r4`) com as falhas explicadas e uma focal verde (`pytest-r5`). O `evidencias` do frontmatter ainda aponta só para `pytest-r3.txt`; cabe ao coordenador atualizar para r4/r5 e registrar o Bloqueado das duas integrações.
- **O3** (revisão google do escopo em `packages/observability`): nada nesta pasta de evidências mostra que foi feita. Continua com o coordenador.

## O que não foi feito

- Exportação real ao Langfuse, nos 2 casos de integração e no 1º cenário de DEP-OBS-001: **Bloqueado**, por falta de instância Langfuse em execução.
- Nenhum arquivo foi editado além deste.
