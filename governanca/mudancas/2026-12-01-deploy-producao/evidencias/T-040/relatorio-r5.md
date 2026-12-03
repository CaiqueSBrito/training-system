# T-040 — análise das quatro falhas R4 e focal R5

Executor: openai, papel rag-backend, dispatch `ctx_daa330c9fa3a`, 2026-12-03.

As duas falhas de `packages/observability/tests/test_integracao_langfuse.py` na R4 ficam **Bloqueado**: o `.env` local aponta para uma instância Langfuse que não está rodando, causando `ConnectError: [Errno 111] Connection refused`. Nenhum desses testes foi alterado nem reexecutado nesta rodada.

As outras duas falhas da R4 foram causadas pela remoção de `cli.TracerProvider` na T-040: `_cli_harness` ainda o usava como base do espião de shutdown. Diferentemente do que dizia o relatório R4, `test_chat_integration.py` não é caso congelado, conforme esclarecimento do coordenador nesta redistribuição. Foi alterado somente o harness: ele envolve o helper real `training_observability.production_tracer_provider`, repassa o ambiente recebido, espia o `shutdown` do provider efetivamente entregue e chama o método original. As asserções dos dois casos continuam idênticas, inclusive a contagem exata do fechamento de todos os recursos. Nenhum import foi reintroduzido na CLI.

| Verificação | Status | Evidência |
| --- | --- | --- |
| Focal única: dois casos CLI + caso novo A1 + 17 casos originais T-040 | Passou | `pytest-r5.txt`: **20 passed in 11.80s**, exit 0. |
| Integração Langfuse R4 | Bloqueado | Instância local ausente; `pytest-r4.txt` preservado integralmente. |
| Asserções dos dois casos CLI | Passou | Diff restrito ao `_cli_harness`; nenhum corpo dos casos alterado. |
| Casos T-040 congelados | Passou | `test_observability_t040.py` intacto, SHA-256 `ca69d54cbe7bc43594f4ab62254809fd9fa8fabdb97f4fcdeb16de01d02fb5bc`. |

Comando único da focal:

```sh
uv run pytest packages/generation/tests/test_chat_integration.py::test_cli_sigint_cancels_turn_exit_130_sanitized_and_closes_everything packages/generation/tests/test_chat_integration.py::test_cli_infrastructure_error_exit_2_sanitized_and_closes_everything packages/generation/tests/test_observability_t040_llm_privacy.py packages/generation/tests/test_observability_t040.py -q
```

SHA-256 de `pytest-r4.txt` preservado: `8dda67f4625a8d3a4aa7a55af2154f4b344d70301255ea0415a235c76403ba32`.

A R5 não substitui a execução completa R4 nem a apresenta como verde; resolve e prova apenas os dois casos de CLI e a regressão A1 no conjunto solicitado. Sem commit, push ou deploy; revisão independente e aceite ficam com o coordenador.
