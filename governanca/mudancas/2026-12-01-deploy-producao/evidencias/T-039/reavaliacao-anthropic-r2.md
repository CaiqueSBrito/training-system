# T-039 R2 — Reavaliação anthropic de A1 e A2 (somente leitura)

- Revisor: anthropic (Claude Code, worker Orca `task_bc4319b89bdd` / `ctx_09646d4c82b8`), 2026-12-02.
- Objeto: correção R2 do executor openai (`ctx_e835d54be577`). Leitura de `relatorio-r2.md`, `pytest-r3.txt`, `real-r2.txt`, `T-039.md` e do diff na árvore de trabalho de `packages/llm/src/training_llm/{retry.py,__init__.py}`, `packages/generation/src/training_generation/agents.py`, `.env.example` e `packages/generation/tests/test_retry_timeout_a1.py`.
- Sobre o commit indicado: o `e3b74a8` é um commit de documentação da T-028 (aprovação google do design do worker), não traz código da T-039. Ele é só o `git_head` registrado pelo roteiro da prova real. O código da R2 **não está commitado**: está na árvore de trabalho, com hashes em `snapshot-r2.json`. Reavaliei a árvore de trabalho.

## Veredito

**A1 resolvido e A2 resolvido.** Do ponto de vista da revisão anthropic, a T-039 está aprovada para A1 e A2. Seguem notas não bloqueantes, e os achados A3, A4 e A5 continuam abertos para decisão da coordenação.

## A1 — timeout por tentativa sem fatiamento, limitado pelo prazo restante

| Verificação | Status | Evidência |
| --- | --- | --- |
| A divisão por `2*attempts` saiu | Passou | `request_http_options` usa `timeout = min(budget.request_timeout, remaining)`, e `native(remaining)` limita a espera a `min(max_delay, remaining)`. |
| Timeout normal igual para 1 ou 3 tentativas | Passou | Conferido localmente: com `turn_budget(180)` e `call_budget(60)` dá 60000 ms para `attempts=1` e `attempts=3`; sem turno dá 59999 ms. Antes era ~9961 ms com 3 tentativas e ~29999 ms com 1. |
| Cada envio limitado pelo prazo restante | Passou | O `request_hook` reduz o timeout de cada tentativa ao restante e recusa a requisição com prazo esgotado. `_traced` e `_run_agent` usam `asyncio.timeout(remaining)`. O laço LiteLLM usa `min(request_timeout, remaining)` por tentativa. |
| O SDK síncrono não dorme além do prazo (embedding) | Passou | `DeadlineTransport`/`DeadlineStream` checam o prazo durante a leitura e, antes de devolver um transitório, conferem se a próxima espera máxima (`initial·2^(n-1)+jitter`, limitada a `max_delay`, a mesma fórmula do `wait_exponential_jitter` do tenacity) cabe no restante. O `TimeoutError` embutido não está no predicado de retry do SDK (só `APIError` com código na lista, `httpx.TimeoutException`/`ConnectError` e erros do aiohttp), então propaga sem nova tentativa. |
| Sem segundo laço nem dublê no produto | Passou | O SDK continua dono do retry nativo. Os transportes acrescentados são HTTPX reais com `retries=0`. |
| Caso de resposta lenta legítima (pedido em A1) | Passou | `test_A1_healthy_fifteen_second_response_uses_one_attempt` (ADK e embedding, espera real de 15 s, 1 requisição). Há também casos de corte em andamento, de espera nativa e de `LLM_TIMEOUT_SECONDS=24`. |
| Prova real sem repetição desnecessária | Passou | `real-r2.txt`: E2, E3, E4, E8 e E10 com 1 tentativa cada (E4 em 1,97 s, E8 em 2,07 s). Isso confirma que o caminho saudável não repete mais. Não prova latência longa real, e o relatório diz isso. |

## A2 — relatório distingue simulado de real

| Verificação | Status | Evidência |
| --- | --- | --- |
| Correção da afirmação "E4 503→200" | Passou | Nota de correção explícita em `T-039.md` (Decisões, 2026-12-02), que mantém o histórico do commit e registra a causa. `relatorio.md` e `relatorio-r2.md` separam o 503→200 (teste com transporte simulado) do turno pago (sem 503 observado). |
| R2 não afirma mais do que mostra | Passou | `relatorio-r2.md` diz que a prova real não recebeu transitório, não demonstra recuperação real de 503 e que o caso de 15 s é só local. |

## Execução desta reavaliação

| Verificação | Status | Evidência |
| --- | --- | --- |
| `test_retry_timeout_a1.py` com `test_retry_t039.py`, uma vez, chaves vazias e HF offline | Passou | 30 passed, 6 warnings (limpeza de tmp de outra tarefa) em 50,66 s |
| Hashes dos casos aprovados | Passou | `test_retry_t039.py` e2a70581…7980 e `test_qdrant_key_b6.py` d2693dc5…80d4, iguais ao frontmatter |
| Focal ampla, prova real, suíte C1 | Não executado | Relatados pelo executor (`pytest-r3.txt`: 129 passed, 2 skipped); não repetidos aqui |

## Notas (não bloqueiam A1/A2)

- **N1 — Mudança de semântica do orçamento por etapa.** `call_budget` agora herda inteiro o prazo do turno quando ele existe, em vez de `min(turno, LLM_TIMEOUT_SECONDS)`. Dentro de um turno, uma etapa com 3 tentativas pode consumir até ~3×60 s mais as esperas, limitada pelos 180 s do turno, e deixar pouco prazo para as etapas seguintes. Isso é coerente com o DEP-RES-001 ("sem ultrapassar o prazo do turno"), mas é uma escolha que a coordenação deve conhecer. Fora de um turno (CLI ou avaliação), o orçamento da chamada continua sendo `LLM_TIMEOUT_SECONDS` no total. Com `attempts=1` nas avaliações, nada muda, e o timeout volta a ser 60 s.
- **N2 — Caso novo sem registro G3.** `packages/generation/tests/test_retry_timeout_a1.py` (sha256 `92a79263…3f43`) não aparece em `casos_aprovados` da T-039. A coordenação ou o humano deve registrá-lo.
- **N3 — Código sem commit.** A prova real r2 tem `git_head` `e3b74a8` e depende da árvore de trabalho fixada em `snapshot-r2.json`. O commit deve levar exatamente esses hashes.
- **Pendentes da revisão anterior:** A3 (esgotamento por prazo no laço LiteLLM vira `timeout`, não erro de provedor), A4 (fingerprint do juiz depende de `LLM_RETRY_*`) e A5 (span sem `training.erro.kind` no caminho `TimeoutError`) não fizeram parte da R2. Continuam abertos para decisão da coordenação.
