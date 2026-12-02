# T-029 — revisão independente (anthropic)

- Tarefa: T-029 (papel `rag-backend`, provedor openai). Revisor: anthropic (Claude Opus 5.5), somente leitura.
- Objeto: commit `d843ab8` (parte T-029: `apps/api/src/training_api/{document_routes,app,config}.py`, `apps/api/README.md`, `apps/api/tests/test_openapi_contratos.py`, `apps/api/tests/run_documentos_http_real.py`, `evidencias/T-029/`).
- Data: 2026-12-01. Dispatch: `ctx_1890e6d2ae4c` (task `task_e9bb4d92af04`).
- Fontes lidas: `AGENTS.md`; `delta.md` (DOC-ENV-001/002/003, DOC-LIM-001, DOC-EST-001); `design.md` §§3, 4, 10–12; `tarefas/T-029.md`; `evidencias/T-029/{interface.md, relatorio.txt, pytest.txt, alteracao-caso-openapi.txt, casos-intactos.txt, real/}`; `training_lineage.documentos` em HEAD; `training_contracts.documentos.normalizar_nome_arquivo`; `csrf.py`, `auth.py`, `chat_body.py`.

## Veredito

**Aprovado com ressalvas menores.** Nenhum achado bloqueante. Os cinco requisitos estão implementados conforme o design §4 e cobertos pelos 51 casos congelados, que passaram nesta revisão. Os achados abaixo são todos `nit` ou observação.

## Execução nesta revisão

| Verificação | Status | Detalhe |
| --- | --- | --- |
| `uv run pytest apps/api/tests/test_api_documentos.py -q` (uma vez, `API_ATTEMPT_KEY_SECRET` aleatório só no ambiente do processo) | Passou | `51 passed in 19.35s`. Ressalva: a árvore de trabalho tem alterações não commitadas de outros workers em `packages/lineage` (`documentos.py`, `tables.py`, `0008_document_request.py`); `apps/api` está idêntico a HEAD. |
| sha256 dos casos congelados T-024/T-025/T-029 | Passou | `conftest.py c770ed17…`, `api_auth_support.py 9e5c1297…`, `test_api_auth.py cb7be243…`, `test_api_chat.py 3df89ae3…`, `api_chat_support.py 3a716b89…`, `test_api_documentos.py f9959792…`, `api_documentos_support.py fc800e47…`: iguais aos `casos_aprovados`. |
| Alteração autorizada do caso OpenAPI (T-026) | Passou | `d843ab8^` = `9a37b5c3…51c48`, atual = `a44ebf4b…07c3b`, como em `alteracao-caso-openapi.txt`. O diff só acrescenta 7 nomes (`DocumentoPedido`, `ListaDocumentos`, `RecusaEnvio`, `EstadoPedido`, `FormatoDocumento`, `MotivoPedido`, `MotivoRecusaEnvio`) ao conjunto `esperados` em `test_openapi_lista_exatamente_os_contratos_usados_pelas_rotas`; nenhuma asserção removida. |
| Snapshot da prova real versus HEAD | Passou | sha256 de `document_routes.py` (`a5cfd26a…`), `app.py` (`b12eeaa3…`) e `config.py` (`580243be…`) em `real/manifest.json` são iguais aos de HEAD. |
| Suíte completa `apps/api` e prova real | Não executado | Fora do escopo desta revisão; conferi as evidências do executor (`pytest.txt`: 183 passed; `real/manifest.json`). |

## Conferência por requisito

| Requisito | Status | Onde |
| --- | --- | --- |
| DOC-ENV-001 | Passou | Sessão (`current_owner_id`) e CSRF (`Depends(require_csrf)`) rodam antes de qualquer leitura, porque a rota não declara corpo (`document_routes.py:74-77`). O dono vem só da sessão. `store` (`document_routes.py:59-71`) faz `lock_owner` → `check_limits` → `enqueue_ingestion(connection, …)` → `repo.create(…)` dentro do mesmo `engine.begin()`, então qualquer exceção desfaz pedido, bytes e job. Falha genérica vira 503 sem mensagem do driver (`:112-115`). Testes: `accepts_content…`, `csrf_without_effect`, `queue_insert_failure_rolls_back`, `auth_precedes_body`. |
| DOC-ENV-002 | Passou | 413 por `Content-Length` antes de `receive` (`:81-87`). No chunked, a leitura acumula até no máximo `max+1` bytes e devolve 413 sem pedir a cauda (`:100-106`). O teto exato é aceito. Testes: `limit_before_reading_tail` (mede `receive`: `[]` com CL, `[65536]*320+[1]` no chunked), `exact_limit_is_accepted`, `configurable`. Um CL malformado é recusado pelo servidor ASGI (uvicorn) antes da app; mesmo assim, a contagem do stream continua valendo. |
| DOC-ENV-003 | Passou | `detectar_formato(…, verificar_descompressao=False)` do pacote `contracts` (ADR-0010 item 4) roda antes da transação; `FormatoRecusado` → 415 com `motivo` categórico (`:60-63`, `:110-111`). Nada é gravado. O `Content-Type` não é usado. |
| DOC-LIM-001 | Passou | Uma pré-checagem sem trava evita ler o corpo à toa (`:54-56`, `:99`). A checagem se repete sob `pg_advisory_xact_lock` por dono na transação (`:66-67`). `LimiteExcedido` → 429 (`:108-109`). Os limites `10/3600/2` são configuráveis (`config.py`). Testes: 11º, 2 ativos, janela/dono, concorrência serializada, pré-checagem sem leitura. |
| DOC-EST-001 | Passou | `GET /documents` e `GET /documents/{id}` filtram por `owner_id` da sessão (`training_lineage.documentos.get/list`). O mesmo `HTTPException(404,'Not Found')` cobre outro dono e inexistente (`:136-137`), com o corpo idêntico ao de inexistente (teste compara `content`). `_public` não expõe dono, sha256, job nem bytes. `DocumentsNoStore` (`:25-41`) força `Cache-Control: no-store` em todas as respostas de `/documents*`, inclusive 401/403/404/422/503. |
| OpenAPI (ADR-0014) | Passou | `response_model` `DocumentoPedido`/`ListaDocumentos`; `RecusaEnvio` declarado para 400/413/415/429 (`:74-76`); teste `openapi_contracts` passou. |
| Sem mock em produto | Passou | Nenhum dublê, dado fixo ou placeholder em `apps/api/src`. O runner real usa Postgres, Qdrant, Gemini, uvicorn/TLS e worker reais, sem retry. |

## Achados

1. **nit** — `apps/api/src/training_api/document_routes.py:100-107`: o pico de memória por envio é cerca de 2× o teto (o `bytearray` mais a cópia `bytes(buffer)` passada a `store`), ou seja, ~40 MiB por corpo e ~160 MiB com os 4 envios em voo do padrão. Isso está dentro do design §4, que limita só a quantidade de corpos simultâneos, mas a cópia é evitável. Sugestão futura: passar `memoryview`/`bytes` sem duplicar, ou documentar o pico no README.
2. **nit** — `apps/api/src/training_api/document_routes.py:31`: importa a API privada `starlette._utils.get_route_path`, como `chat_body.py:3` já fazia. Uma atualização do Starlette pode quebrar o middleware de `no-store` e expor respostas privadas a cache. Há caso cobrindo o cabeçalho, mas convém registrar o acoplamento.
3. **nit** — `apps/api/src/training_api/document_routes.py:133`: um `pedido_id` fora do formato UUID recebe 422 da validação do FastAPI, não 404. Isso não revela a existência nem o dono de um pedido, e o cenário de DOC-EST-001 (outro dono × inexistente, ambos UUID) está atendido. Fica só registrado.
4. **nit** — `apps/api/src/training_api/document_routes.py:74-76`, `:97`, `:115`: os 503 (orçamento de corpos em voo com `Retry-After` e falha de banco/fila) não aparecem em `responses` do OpenAPI. O design §4 só exige `RecusaEnvio` para 400/413/415/429, então não é desvio; o frontend apenas não terá o 503 tipado.
5. **observação de processo** — o commit `d843ab8` junta a T-029 e a T-017 (`Refs: T-029, T-017`), com arquivos da T-017 (`evidencias/T-017/*`, `tarefas/T-017.md`). As duas referências estão no trailer, mas um commit por tarefa facilitaria rastrear e reverter. A decisão é do humano.
6. **observação de governança** — `governanca/mudancas/arquivo/2026-11-26-apps-api-autenticacao/tarefas/T-026.md:13` já traz o sha256 novo `a44ebf4b…`, mas mantém `em: 2026-11-26`. A alteração está registrada na linha 47 (2026-12-01). Ajustar a data é tarefa do coordenador.

## Pontos conferidos sem achado

- Ordem da rota igual ao design §4: 401 → 403 → 413 (CL) → 400 (nome) → 503 (orçamento) → 429 (pré-checagem) → leitura limitada → 415 → transação (429 sob trava) → 202.
- O semáforo é liberado em `finally` em todos os caminhos (`:116-117`), inclusive 413, 415 e 429.
- `X-File-Name`: `%` malformado, UTF-8 inválido e a recusa de `normalizar_nome_arquivo` (`ValueError`) viram 400 `nome_arquivo_invalido` (`:88-94`).
- O log de falha registra só o tipo da exceção, sem SQL, bytes ou nome (`:114`). `real/api.log` está vazio, e `real/segredos-conferidos.txt` confirma que nenhuma credencial vazou.
- Nenhuma dependência nova: `pyproject`/lock fora do diff.
