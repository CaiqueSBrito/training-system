# Revisão de transporte `google` — T-028 R6

Revisor: `google` (worker Orca `task_14fec4c4aa12`, dispatch `ctx_33e131e90c4e`) | Data: 2026-12-02  
Commit local revisado: `152269e` (`packages/ingestion/src/training_ingestion/protocol.py`, `packages/ingestion/tests/test_classificacao_transporte_r6.py`)  
Referências lidas: `governanca/mudancas/2026-11-30-apps-worker-upload/evidencias/T-028/relatorio-transporte-r6.md`, `apps/worker/src/training_worker/jobs.py`.  
Escopo: revisão estática somente leitura (sem repetir suíte, sem chamadas remotas, sem gates e sem commit). Nota do despacho: o commit local está integrado, mas o push reportou falha ao atualizar `refs/remotes/origin/main.lock` (entrega remota ainda não confirmada).

## Veredito

**Aprovado.** A classificação em `DurableIngestionProtocol._failure_category` usa exclusivamente causas tipadas (sem heurística por texto), separa com precisão falhas transitórias de rede de erros de programação/respostas HTTP definitivos, preserva os limites de tentativas e não vaza mensagens, URLs, corpos ou cabeçalhos.

## Conferência ponto a ponto

| Critério | Análise (`arquivo:linha`) | Status |
| --- | --- | --- |
| **Causas tipadas Qdrant/httpx sem heurística por texto** | `packages/ingestion/src/training_ingestion/protocol.py:492-522`: ativa inspeção da cadeia apenas para `ResponseHandlingException`, `httpx.TransportError` e `httpx.HTTPStatusError`; classifica apenas por `isinstance` e `current.errno in network_errnos`, seguindo `source` (apenas em `ResponseHandlingException`), `__cause__` (com precedência) e `__context__` (apenas se `not __suppress_context__`). Nenhuma leitura de `str(exc)`, `args`, URL, corpo ou headers (`test_classificacao_transporte_r6.py:114-122` prova com `__str__` lançando `AssertionError`). | Conforme |
| **Rede transitória** | `protocol.py:494-496,511-515`: marca `network = True` apenas para `httpx.NetworkError`, `httpx.TimeoutException`, `httpx.RemoteProtocolError`, `ConnectionError`, `TimeoutError` e `OSError` com `errno` inequívoco de rede (`ECONNREFUSED`, `ECONNRESET`, `ECONNABORTED`, `ENETDOWN`, `ENETUNREACH`, `EHOSTUNREACH`, `ETIMEDOUT`, `EPIPE`, `ENOTCONN`). `network = True` não retorna antecipadamente, permitindo que vetos em outro ramo da cadeia prevaleçam. Wrapper genérico (`httpx.TransportError`, `RuntimeError`, `None`) sem causa tipada de rede falha fechado para `('internal', None, False)`. | Conforme |
| **Erros de programação e respostas HTTP definitivos** | `protocol.py:506-510`: veta imediatamente para `('internal', None, False)` qualquer ocorrência na cadeia de `httpx.HTTPStatusError`, `UnexpectedResponse`, `TypeError`, `ValueError` (incluindo `ValidationError` do Pydantic), `AttributeError`, `AssertionError`, `LookupError`, `httpx.InvalidURL`, `httpx.LocalProtocolError`, `httpx.UnsupportedProtocol`, `httpx.DecodingError` e `httpx.TooManyRedirects`, mesmo quando acompanhados de causa/contexto antigo de rede. Respostas HTTP 4xx e 5xx permanecem definitivas, preservando a política HTTP. | Conforme |
| **Limites de cadeia e de tentativas** | `protocol.py:499-503`: proteção contra ciclos via `seen` (`id(current)`, seguro pois a cadeia permanece referenciada durante o loop) e teto rígido de 64 nós (`len(seen) >= 64` → `('internal', None, False)`). No worker (`apps/worker/src/training_worker/jobs.py:24,37-41,92-97,166-172`), `('storage', None, True)` segue limitado a `TENTATIVAS_INGESTAO = 8` com backoff exponencial até `600 s` e encerramento definitivo em `FALHOU` / `INDISPONIBILIDADE_TEMPORARIA` ao esgotar tentativas. | Conforme |
| **Ausência de vazamento** | `protocol.py:480-535`: retorna apenas `(categoria, status_code, retryable)` sem incluir mensagens ou atributos da exceção e sem emitir logs (`test_classificacao_transporte_r6.py:44,119-122`). No worker (`jobs.py:163,170`), o log registra apenas categoria e nome do tipo, e `IngestaoTransitoria(failure.category) from None` suprime a cadeia do SDK antes da fila. | Conforme |
| **Cobertura dos casos R6** | `packages/ingestion/tests/test_classificacao_transporte_r6.py:34-122`: cobre causas de rede via Qdrant (15), `httpx` direto (3), programação/wrappers não comprovados (15), HTTP 4xx/5xx com causa antiga de rede (20), cadeias `source`/`__cause__`/`__context__` e supressão, veto por erro de programação, ciclos/fontes malformadas, cadeia longa (>64) e ausência de leitura/log de `__str__`. Prova focal do autor: 117 testes passaram (`relatorio-transporte-r6.md:3`). | Conforme |

## Achados

Nenhum achado.
