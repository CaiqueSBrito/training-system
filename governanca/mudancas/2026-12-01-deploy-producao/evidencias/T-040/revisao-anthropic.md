# Revisão anthropic — T-040 (commit 47e52af, autor openai)

- Revisor: anthropic (Claude Opus 5.5), somente leitura, Orca `task_8cdc57af583b` / `ctx_c386f92f4718`
- Data: 2026-12-03
- Base: `AGENTS.md`, `delta.md` (DEP-OBS-001), `tarefas/T-040.md`, `evidencias/T-040/` (pytest, pytest-r2, pytest-r3, escopo-observability.txt), `docs/adr/0005-observabilidade-langfuse-otel.md` (emenda de 2026-12-02), `git show 47e52af`.

## Veredito

**Mudanças solicitadas.** Há um achado bloqueante (A1): em produção, o prompt completo de sistema continua indo ao Langfuse no span `call_llm`, pelo atributo `llm.invocation_parameters`. O restante da entrega está conforme.

## Checagens

| # | Item | Status | Evidência |
| --- | --- | --- | --- |
| 1 | Uma configuração única de observabilidade, sem duplicação | Passou | `production_tracer_provider` (`packages/observability/src/training_observability/production.py`) é o único ponto de criação do provider em `apps/api/.../chat_runtime.py:44`, `apps/worker/.../cli.py:14`, `packages/generation/.../cli.py:73`; os jobs do worker recebem o mesmo provider por `create_worker_app` e `register_jobs`. Fora de testes, nenhum `TracerProvider()` direto resta nos pontos de entrada. Fora de testes, `configure_observability(` só é chamado pelo helper. |
| 2 | Sem Langfuse ligado, nada é exportado e o turno conclui | Passou | O helper só liga o exportador se `LANGFUSE_PUBLIC_KEY` ou `LANGFUSE_SECRET_KEY` estiver preenchida. Sem elas, usa um `TracerProvider` sem processador. `test_actual_chat_completes_and_exports_only_when_enabled[False]` usa Postgres e Qdrant reais e o turno termina `ok`, com 0 spans. `test_host_without_credentials_stays_off` mostra que só `LANGFUSE_HOST` mantém tudo desligado. |
| 3a | Em produção, o ADK usa `TraceConfig(hide_inputs=True, hide_outputs=True)` | Passou | `production.py:26` → `configure_observability(adk_trace_config=…)` → `instrument_google_adk(..., trace_config=…)` → `instrumentor.instrument(config=…)`. |
| 3b | `input.value`, `output.value` e as mensagens não vão aos spans | Passou | No OpenInference instalado (`openinference/instrumentation/config.py:364-391`), `hide_inputs` e `hide_outputs` trocam `input.value` e `output.value` por `__REDACTED__` e descartam `llm.input_messages.*` e `llm.output_messages.*`. Isso foi confirmado no experimento abaixo. |
| 3c | Sem prompt completo nos atributos (DEP-OBS-001) | **Falhou** | Ver A1. |
| 4 | Hierarquia, `user_id`, `session_id` e `chat_turn_id` continuam | Passou | `test_adk_masks_content_preserves_hierarchy_and_identifiers` confere a cadeia `chat_turn → invocation → agent_run`, um único `trace_id`, `user.id` e `session.id` na raiz e na `invocation`, e `turn-t040` na raiz. No experimento, `call_llm`, `agent_run` e `invocation` ficam sob `chat_turn`. |
| 5 | Shutdown do provider exatamente uma vez | Passou | Na api, o `ExitStack.enter_context` fecha no `close()` ou no erro do construtor. O worker usa `with`, inclusive na falha. A CLI chama `resources.close` no `finally`. `ObservabilityHandle.shutdown` é idempotente e chama `tracer_provider.shutdown()` uma vez. Os testes com espião em `TracerProvider.shutdown` dão `count == 1` em api, cli e worker, com e sem Langfuse, com sucesso e com falha. |
| 6 | Nenhum segredo em atributo ou log | Passou | Com configuração parcial, o erro não contém a chave secreta (`test_incomplete_configuration_is_rejected_without_secret`). O span `worker_ingestion` tem `record_exception=False`, `set_status_on_exception=False` e só os atributos `training.job.id`, `training.job.attempt` e `training.job.failed`; o teste injeta conteúdo e segredo na exceção e não acha nenhum dos dois. O `repr` de `ObservabilityConfig` mascara `secret_key`. Os logs novos do diff não incluem valores de configuração. |
| 7 | Casos congelados intactos; padrão de `configure_observability` inalterado | Passou | Nenhum arquivo em `packages/observability/tests/` mudou no commit, e `test_spans_e_adk.py` está intacto. `adk_trace_config=None` por padrão: `instrument()` é chamado sem `config`, e o comportamento é o mesmo de antes. O sha256 de `test_observability_t040.py` (`ca69d54c…fb5bc`) confere com `casos_aprovados`. |
| 8 | Testes novos (uma execução) | Passou | `uv run pytest packages/generation/tests/test_observability_t040.py -q`: **17 passed in 6.48s** (2026-12-03, nesta revisão). |

## Achados

### A1 — bloqueante: o prompt completo de sistema vai ao Langfuse em `llm.invocation_parameters`

- **Requisito**: DEP-OBS-001, "sem conteúdo de documento, prompt completo nem segredo nos atributos"; emenda da ADR-0005, "o conteúdo de entrada e saída deixa de ir para os spans".
- **Fato**: o instrumentor do OpenInference grava em `llm.invocation_parameters` do span `call_llm` o `GenerateContentConfig` serializado. Esse objeto inclui `system_instruction`, onde fica o texto integral do prompt (classificador, pedagógico ou geração), porque `agents.py:285-288` define `instruction=self._instruction(self.prompts[prompt].text)`. `hide_inputs` e `hide_outputs` não cobrem esse atributo; quem o cobre é `hide_llm_invocation_parameters` (`config.py:158`, `config.py:362`).
- **Reprodução** (sem rede, só em memória): um script fora do repositório monta um `LlmAgent` com `BaseLlm` falso e `instruction='INSTRUCAO-PROMPT-SENSIVEL'`, sob `production_tracer_provider(ENV)`, com o exportador OTLP trocado por `InMemorySpanExporter`, como no teste. Resultado:
  ```
  call_llm openinference.instrumentation.google_adk LEAKS: {'llm.invocation_parameters': '{"system_instruction":"INSTRUCAO-PROMPT-SENSIVEL\n\nYou are an agent. ...'}
  agent_run [a] ... ok
  invocation [x] ... ok
  chat_turn training_observability ok
  ```
  O texto do documento, que vai na mensagem do usuário, e a saída gerada não apareceram em nenhum span. O que vazou foi só o prompt de sistema.
- **Lacuna de teste**: `test_adk_masks_content_preserves_hierarchy_and_identifiers` usa um `BaseAgent` que não chama LLM. Por isso o span `call_llm`, que é onde ocorre o vazamento, nunca é exercitado.
- **Correção sugerida** (sem dependência nova): incluir `hide_llm_invocation_parameters=True` no `TraceConfig` de `production.py`. Além disso, criar um caso novo com `LlmAgent` e um `BaseLlm` dublê que verifique a ausência da instrução e da saída em todos os atributos exportados. O caso novo passa pelo gate de casos do humano. A emenda da ADR-0005 cita só `hide_inputs` e `hide_outputs`; cabe ao orquestrador ou ao humano decidir se o novo campo exige um ajuste do arquiteto no texto da emenda. Atenuante: os prompts já ficam na gestão de prompts do próprio Langfuse, então o impacto em confidencialidade é baixo. Mesmo assim, o texto de DEP-OBS-001 proíbe explicitamente o prompt completo nos atributos.

### O1 — observação: mascaramento ligado ao Langfuse, não ao ambiente

O helper mascara sempre que o Langfuse está ligado, inclusive fora da produção, por exemplo com `LANGFUSE_TRACING_ENVIRONMENT=test`. A emenda diz que "fora da produção vale o padrão atual". O desvio é mais restritivo e não afeta os casos congelados, que chamam `configure_observability` direto. Não bloqueia, mas convém registrar a decisão na tarefa ou ajustar o texto.

### O2 — observação: evidência registrada é parcial

O frontmatter aponta para `pytest-r3.txt`, que tem "10 passed, 7 deselected", ou seja, um subconjunto. A última execução do arquivo completo registrada (`pytest-r2.txt`) termina com 2 falhos. A execução completa desta revisão (17 passed) cobre a lacuna, mas a evidência da tarefa deveria trazer o arquivo completo verde.

### O3 — observação: escopo em `packages/observability`

O `escopo-observability.txt` diz que o escopo pontual em `packages/observability`, pasta do papel `avaliacao-observabilidade`, exige "revisão google". Esta revisão anthropic não substitui essa revisão. Pelo que está registrado em `evidencias/T-040/`, a revisão google existente cobre só a emenda da ADR-0005.

## O que não foi feito

- Exportação real ao Langfuse da pilha, com leitura pela API pública (1º cenário de DEP-OBS-001): **Não executado**. Está fora desta revisão somente leitura.
- Nenhum arquivo foi editado além deste. O script do experimento ficou fora do repositório, no diretório temporário da sessão.
