# T-040 R2 — correção de A1

Executor: openai, papel rag-backend, dispatch `ctx_d56b236a8f1e`, 2026-12-03.

- `production.py`: acrescentado `hide_llm_invocation_parameters=True` ao `TraceConfig` do helper compartilhado, conforme decisão de 2026-12-03 da tarefa.
- Caso novo em `packages/generation/tests/test_observability_t040_llm_privacy.py`: `LlmAgent`, `Runner` e instrumentação ADK reais; apenas modelo e exportador são dublês locais de teste. Confere que uma chamada recebe instrução/documento e produz resposta, gera `call_llm` e preserva a cadeia `chat_turn → invocation → agent_run → call_llm`, trace único, `user.id`, `session.id` e `chat_turn_id`. Em todos os spans, exige ausência de `llm.invocation_parameters` e mensagens, valores de entrada/saída ausentes ou `__REDACTED__`, sem instrução, documento, resposta ou segredo nos atributos.
- Sem dependência nova, alteração de casos congelados, commit, push ou deploy.

| Verificação | Status | Evidência |
| --- | --- | --- |
| Novo caso A1 e 17 casos originais T-040 | Passou | Incluídos na execução única abaixo; nenhum aparece entre os quatro testes falhos. |
| Suíte completa observability + generation | Falhou | `uv run pytest packages/observability packages/generation -q`, executado uma única vez, exit 1: **241 passed, 4 failed**, 133,78 s; saída integral em `pytest-r4.txt`. |
| Integração Langfuse (2 casos) | Bloqueado | Os testes falharam com `httpx.ConnectError: [Errno 111] Connection refused` no endpoint configurado. Não há prova de exportação real bem-sucedida nesta rodada. |
| CLI: SIGINT e erro de infraestrutura (2 casos) | Falhou | O harness congelado de `test_chat_integration.py:608` usa `cli.TracerProvider`, removido pela implementação anterior da T-040, e recebe `AttributeError` antes de executar a CLI. Não alterado nesta correção pontual. |
| Casos congelados intactos | Passou | Nenhum diff em testes existentes de observability/generation; SHA-256 de `test_observability_t040.py`: `ca69d54cbe7bc43594f4ab62254809fd9fa8fabdb97f4fcdeb16de01d02fb5bc`. |
| Validador na retomada | Falhou | Hash congelado T-041 divergente por alteração concorrente autorizada; coordenador confirmou a origem e mandou prosseguir (`msg_74df3e5476ba`), sem tocar no arquivo. |
| Validador após regularização concorrente | Passou | `uv run validar-governanca`: 10 mudanças, 41 tarefas, 65 requisitos. |
| Whitespace do diff | Passou | `git diff --check`, exit 0. |

SHA-256 do novo caso: `56a8a0f20a179f0c93feac02061a3632e3cbdc9bc0a9ea69264826eb39e2038a`.

O caso novo não faz chamadas de rede nem chamadas pagas. A execução da suíte completa incluiu também os dois smokes reais preexistentes de `test_geracao_real.py`, que passaram; essa execução integral não é apresentada como exclusivamente offline.

Pendente: revisão entre provedores, registro do caso novo pelo coordenador, tratamento das quatro falhas e aceite final; nenhuma repetição da suíte foi feita.
