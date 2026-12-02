# T-039 — Revisão anthropic (somente leitura)

- Tarefa: T-039 (DEP-RES-001 e B6 da T-033), commit `6fb4910`, executor openai / rag-backend.
- Revisor: anthropic (Claude Code, worker Orca, `task_50efff88f149` / `ctx_c3d331440497`), 2026-12-02.
- Escopo lido: `AGENTS.md`; `delta.md` (DEP-RES-001); `tarefas/T-039.md`; `evidencias/T-039/` (relatorio, real.txt, real/chat-diagnostico.json, escopo-evals); diff de `packages/llm` (`retry.py`, `__init__.py`), `packages/generation` (`agents.py`, `settings.py`, `chat.py`, `cli.py`), `packages/ingestion/indexing.py`, `apps/api/chat_runtime.py`, `apps/worker/isolation.py`, `evals/runner_{geracao,ressalvas}.py`; SDK instalado `google/genai/_api_client.py` e `google/adk/models/google_llm.py`.
- Diffs de `evals/` foram lidos só para conferir a tentativa única; a revisão dona é a google.

## Veredito

**Reprovado — mudanças pedidas.** O desenho de retry está correto em quase todos os itens, mas o modo como o prazo é repartido reduz o timeout de cada requisição Gemini (ADK e embedding) de 60 s para cerca de 10 s. Com isso, chamadas saudáveis e lentas passam a falhar por timeout e são repetidas. A prova real mostra exatamente esse padrão. Há também uma afirmação na tarefa e no commit que a evidência não sustenta.

## Achados

### A1 — Alta: o timeout por requisição cai para cerca de 10 s e cria falsos transitórios

`retry.request_http_options` define `timeout = remaining / (2 * attempts)`. Com `call_budget(LLM_TIMEOUT_SECONDS=60)` em `_traced` e o padrão `attempts=3`, isso dá cerca de 10 s por requisição em E3, E4 e E8 (via `_transport_config` do ADK) e no embedding (`call_budget(60)` em `_embed`). Conferido localmente:

```
with call_budget(60): request_http_options(RetryPolicy())           -> timeout=9961 ms, max_delay=8.0
with call_budget(60): request_http_options(RetryPolicy(attempts=1)) -> timeout=29999 ms
```

Antes da mudança, cada chamada tinha 60 s e uma tentativa. `httpx.TimeoutException` entra em `_HTTPX_TRANSIENT_EXC` do SDK, então uma geração que leve mais de 10 s é cortada e repetida, possivelmente com custo duplicado, e pode esgotar as 3 tentativas sem que o provedor tenha falhado.

Evidência na própria prova real (`real/chat-diagnostico.json`): E4 levou 9,92 s, rente ao corte. E8 levou 19,7 s com a primeira chamada lógica em `attempts=2`, o que é compatível com um ReadTimeout de 10 s, espera e nova requisição. O relatório diz que não infere o status dessa falha. A contagem e a duração apontam para timeout local, não para 503.

Isso contraria o objetivo do DEP-RES-001 (repetir erro *transitório do provedor*) e muda, sem aprovação, um parâmetro de transporte da geração. A tentativa única das avaliações também é afetada: o timeout cai de 60 s para 30 s.

Correção sugerida: manter o timeout por requisição igual ao vigente (`LLM_TIMEOUT_SECONDS`, limitado só pelo prazo restante, como já faz o `request_hook`). O prazo da chamada e o do turno devem limitar o total (o `asyncio.timeout` em `_traced` e o `request_hook` já fazem isso), em vez de fatiar o orçamento por tentativa. Se isso for inviável no caminho síncrono do embedding, fatiar só esse caminho e registrar a decisão. Falta também um caso de teste: resposta legítima de ~15 s com `attempts=3` deve concluir em 1 tentativa.

### A2 — Média: a tarefa e o commit afirmam algo que a evidência não mostra

O frontmatter/Decisões da `T-039.md` diz "E4 com 503 seguido de 200", e a mensagem do commit diz "Turno real: E4 503 -> 200". A evidência registra `E4 attempts=1` e `E8 attempts=2` com causa desconhecida (o próprio `relatorio.md` diz isso). A recuperação de 503 está provada só nos testes locais com transporte controlado. O texto da tarefa precisa ser corrigido pelo orquestrador. O commit fica como está, mas este registro serve de nota.

### A3 — Baixa: um 503 pode acabar classificado como `timeout`

Em `retry_async`/`retry_sync` (juízes LiteLLM), quando a próxima espera não cabe no prazo, o laço levanta `TimeoutError('Prazo insuficiente…') from None` e descarta o erro do provedor. O turno termina com `kind='timeout'`, sem `status_code=503`. O segundo cenário do DEP-RES-001 pede "erro de provedor". Sugestão: relançar o último erro transitório nesse caso. O caminho nativo do SDK já relança o `APIError`.

### A4 — Baixa: o fingerprint do juiz de ingestão passa a depender de `LLM_RETRY_*`

`injection_judge_spec` agora inclui `transport_retry` e uma nova `JUDGE_CONFIG_VERSION`. A proveniência fica mais fiel, mas ambientes com políticas diferentes (avaliação `attempts=1` × produção `attempts=3`) passam a gerar `config_sha256` diferentes para o mesmo juiz, prompt e modelo. Isso não estava no escopo da tarefa. O orquestrador deve confirmar se é desejado.

### A5 — Nota: no caminho `TimeoutError` de `_traced`, o span não recebe `training.erro.kind`

`training.provider.attempts` é registrado, mas `training.erro.kind='timeout'` não, ao contrário do caminho `GenerationError`. Isso é cosmético.

## Conferência ponto a ponto

| Item pedido | Status | Observação |
| --- | --- | --- |
| Só 408/429/500/502/503/504 e conexão repetem | Passou | `TRANSIENT` em `retry.py`. O SDK usa `http_status_codes=list(TRANSIENT)`, mais `httpx.TimeoutException`/`ConnectError`. LiteLLM usa `status_code` ou exceções de conexão/timeout. |
| 400/402/403 nunca repetem | Passou | `transient()` devolve False para outro `status_code`, e o SDK só repete `APIError` com código na lista. Coberto em `test_retry_t039.py` (inclusive 503→402). |
| Backoff exponencial com jitter e teto | Passou | No nativo, `wait_exponential_jitter(initial, max, exp_base=2, jitter)`. No LiteLLM, `min(max_delay, initial·2^(n-1)+U(0,jitter))`. |
| Tentativas e esperas dentro do prazo do turno | Passou com ressalva | `turn_budget`/`call_budget` via ContextVar, `asyncio.timeout(remaining)` em `_traced`, `request_hook` limita o timeout ao restante e o laço não dorme se a espera não cabe. A ressalva é o A1: o prazo é respeitado à custa de um timeout por requisição curto demais. |
| Contagem exata no trace e em `GenerationError` | Passou | O hook de requisição HTTPX conta envios reais. `record_attempts` vai para o span (`training.provider.attempts`) e para `provider_attempts` do diagnóstico, e `exc.attempts` entra no `repr`. Não há multiplicação: no SDK, `retry_options` por requisição substitui o `_retry` do cliente (`_api_client._request`/`_async_request`) em vez de aninhar. |
| Retry interno do LiteLLM desligado | Passou | `num_retries=0` e `max_retries=0` em E2/E10 (`agents.py`) e no juiz de ingestão. Não há Router. O guarda de `runner_geracao` continua exigindo os dois zeros. |
| Avaliações com tentativa única | Passou com ressalva | `runner_geracao` e `runner_ressalvas` usam `RetryPolicy(attempts=1)`. Nenhum outro runner de `evals/` constrói esses clientes. O timeout por requisição caiu para ~30 s (A1). A revisão google é a dona. |
| B6: `QDRANT_API_KEY` em todos os clientes | Passou | Os três pontos de produção (`IndexingPipeline.from_env`, `ChatRuntime`, `ingest_child`). Fora disso, só o harness `apps/web/e2e-estudo` (teste, Qdrant descartável). |
| B6 sem vazar em repr/log | Passou | `field(repr=False)` e ausente vira `None`. O teste confere repr/log e o header `api-key`. |
| Prompts, modelos e parâmetros de geração inalterados | Passou com ressalva | Prompts, modelos, temperatura, `response_format` e schemas estão iguais, e os hashes de prompt no diagnóstico batem com as versões offline. A mudança está no timeout de transporte (A1) e no fingerprint do juiz (A4). |

## Execução

| Verificação | Status | Evidência |
| --- | --- | --- |
| `test_retry_t039.py` (uma vez, chaves vazias, HF offline) | Passou | 22 passed em 32,50 s |
| `test_qdrant_key_b6.py` (uma vez) | Passou | 4 passed em 5,00 s |
| Hashes dos casos aprovados | Passou | `e62a7058…7980` e `d2693dc5…80d4`, iguais ao frontmatter |
| Suíte ampla, prova real, RAGAS | Não executado | Fora do escopo desta revisão |

Os testes passam porque o transporte local responde em milissegundos e, por isso, não exercitam o A1.

## O que falta para aprovar

1. Corrigir o A1 e acrescentar um caso de resposta lenta legítima. Uma nova prova real deve mostrar E4/E8 com `attempts=1` sem falha do provedor.
2. Corrigir o texto da T-039 (A2).
3. Decidir o A3 e o A4: corrigir ou registrar a decisão na tarefa.
