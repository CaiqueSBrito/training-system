# Design — apps/worker com Procrastinate e envio de documentos pela API

Tarefa: T-027 (papel `arquiteto`, anthropic; revisor google). Requisitos: DOC-ENV-001, DOC-ARM-001, WRK-JOB-001, WRK-REC-001, e a interface que T-028 e T-029 usam para DOC-ENV-002/003, DOC-LIM-001, DOC-EST-001 e WRK-ING-001.

Fontes: proposta e G1 (2026-11-30: 20 MiB; bytes no Postgres apagados ao terminar; 10 envios/h e 2 ingestões simultâneas por usuário; `procrastinate` 3.12.0 aprovada), `delta.md`, ADR-0008, ADR-0010, ADR-0012, ADR-0014, ADR-0017. O código-fonte da Procrastinate 3.12.0 foi lido (wheel oficial do PyPI, só leitura, fora do repositório) para confirmar as APIs citadas abaixo; nada foi instalado.

Atualização documental da T-028: `evidencias/T-028/relatorio-r7.md`, `relatorio-r8.md`, `relatorio-r9.md` e `classificacao-erros.md` registram a Alternativa A implementada e a ordem dos limites. A repetição de transporte do provedor vem da T-039 (`../2026-12-01-deploy-producao/evidencias/T-039/relatorio.md` e `packages/llm/src/training_llm/retry.py`); esta atualização descreve o código, sem conceder aceite ou substituir as limitações das provas.

## Contexto

- A ingestão (`training_ingestion.ingest_document(path, owner_id, *, engine, document_id=None, env_file='.env')`) recebe um **caminho** e decide o formato pela extensão (`.pdf`, `.docx`, `.md`, `.markdown`). É idempotente por `(owner_id, sha256)` (reserva `ingestion_reservation` com lease de 900 s, ING-REC-001) e já classifica as falhas:
  - `IngestionError(<código>[: detalhe])`: recusa definitiva (`formato_nao_suportado`, `arquivo_vazio`, `tamanho_excedido`, `falha_no_parse`, `documento_sem_texto`, `tabela_excede_teto`, `teto_menor_que_codepoint`, `dono_invalido`);
  - `IngestionStageError(category, retryable=…)` com `category` ∈ `provider`, `invalid_output`, `timeout`, `configuration`, `storage`, `conflict`, `legacy_insufficient`, …;
  - `IngestionBusy` (outra execução segura a reserva) e `IngestionLeaseLost` (fencing recusou a publicação).
  - O resultado traz `chunks` = só os chunks **autorizados** (os bloqueados pela verificação de injeção ficam fora).
- A linhagem usa SQLAlchemy **síncrono** com psycopg 3 e Alembic com uma cadeia linear (`0001`…`0006`); `training_lineage.migrate(engine, target)` recusa mais de uma *head*.
- A `apps/api` já tem: engine assíncrono só para autenticação (ADR-0017, `pool_size=5, max_overflow=5`), `app.state.lineage_engine` síncrono (padrão do SQLAlchemy, 5 + 10), engine do chat (`chat_pool_size=4`, sem overflow), `require_csrf`, `current_owner_id`, 404 igual para outro dono e inexistente, `Cache-Control: no-store` nas leituras.
- Procrastinate 3.12.0 (lido no código): `Task.configure(connection=…)`/`App.configure_task(name=…, connection=…)` aceitam uma conexão psycopg externa e executam o `INSERT` nela sem abrir o pool nem dar commit (`JobManager.batch_defer_jobs` → `execute_query_all_with_connection`); `queueing_lock` impede dois jobs `todo` iguais (`AlreadyEnqueued`); `lock` impede dois jobs iguais rodando juntos; `RetryStrategy`/`BaseRetryStrategy`; `job.attempts` começa em 0 e sobe a cada nova tentativa, inclusive no `retry_job` de job travado; `get_stalled_jobs()` + `retry_job()` é o caminho documentado para job `doing` de worker morto (heartbeat); tarefas síncronas rodam em thread (`sync_to_async`); `schema.sql` cria tipos, 4 tabelas (`procrastinate_jobs`, `_workers`, `_periodic_defers`, `_events`), funções e gatilhos, sem `CONCURRENTLY` (sha256 do arquivo em 3.12.0: `224a8d0fcaf5ff862aa7d9149169a1733687cf90a3b2494c630ae6d7a500e98b`).

## Decisão

### 1. Onde cada coisa mora (ADR-0010)

| Peça | Local | Dono / tarefa |
| --- | --- | --- |
| Contrato do pedido (estados, motivos, resposta HTTP), validação de formato pelo conteúdo e normalização do nome | `packages/contracts/src/training_contracts/documentos.py` (novo) | `arquiteto` / T-027 (casos no G3; implementação depois do G3) |
| Migrações da fila e do pedido; tabelas; repositório do pedido; enfileiramento; reconciliação de banco | `packages/lineage` (`migrations/versions/0007_*`, `0008_*`, `tables.py`, novo `documentos.py`, novo `fila.py`) | `rag-backend` / T-028 |
| Processo worker, job de ingestão, política de tentativas, job de reconciliação | `apps/worker` (novo membro do workspace) | `rag-backend` / T-028 |
| Rotas `POST /documents`, `GET /documents`, `GET /documents/{id}`, limite do corpo e de taxa | `apps/api` | `rag-backend` / T-029 |

Motivo: o enfileiramento é usado pela API (envio) e pelo worker (reconciliação), e a validação de formato pela API (415) e pelo worker (bomba de zip). ADR-0010 item 4 manda que caso de uso usado pelas duas apps seja função de pacote. `packages/lineage` já é o dono do Postgres da aplicação, onde a fila mora (ADR-0012); por isso `procrastinate` vira dependência de `packages/lineage` (aprovada no G1) e a `apps/worker` a recebe por ali.

### 2. Tabelas do pedido (migração `0008_document_request`, T-028)

Duas tabelas, para que listar e consultar estado nunca toque nos bytes e para que apagar os bytes seja um `DELETE` (o TOAST é liberado pelo vacuum), não uma reescrita da linha do pedido.

`document_request`

| Coluna | Tipo | Restrição |
| --- | --- | --- |
| `request_id` | `UUID` | PK, gerado pela aplicação (`uuid4`) |
| `owner_id` | `TEXT` | `NOT NULL`, `owner_id ~ '[^[:space:]]'` (forma textual do `app_user.id`, como na linhagem) |
| `filename` | `TEXT` | `NOT NULL`, `char_length BETWEEN 1 AND 255`, sem `/`, `\` nem caracteres de controle (`filename !~ '[[:cntrl:]/\\]'`); o valor já sai de `normalizar_nome_arquivo` |
| `format` | `TEXT` | `NOT NULL`, `IN ('pdf','docx','markdown')` — formato **detectado pelo conteúdo** |
| `size_bytes` | `BIGINT` | `NOT NULL`, `> 0` (o teto é configuração, não restrição de banco) |
| `sha256` | `TEXT` | `NOT NULL`, `~ '^[0-9a-f]{64}$'`; mantido para sempre (DOC-ARM-001) |
| `state` | `TEXT` | `NOT NULL`, `IN ('pendente','processando','pronto','recusado','falhou')` |
| `reason` | `TEXT` | `(state IN ('recusado','falhou')) = (reason IS NOT NULL)`; `state='recusado'` ⇒ `reason` ∈ `MOTIVOS_RECUSADO`; `state='falhou'` ⇒ `reason` ∈ `MOTIVOS_FALHOU` |
| `document_version_id` | `TEXT` | `REFERENCES document_version`, nulo; `state='pronto'` ⇒ não nulo; `state='pendente'` ⇒ nulo |
| `job_id` | `BIGINT` | `NOT NULL`; id do job Procrastinate **vigente** (sem FK: a tabela da fila é da Procrastinate e pode ser limpa por ela) |
| `attempt` | `INTEGER` | `NOT NULL DEFAULT 0`, `>= 0`; tentativa vigente do job, usada no fencing junto com `job_id` |
| `requeues` | `INTEGER` | `NOT NULL DEFAULT 0`, `BETWEEN 0 AND 3` (reenfileiramentos pela reconciliação) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT clock_timestamp()` |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT clock_timestamp()`, `>= created_at` |
| `finished_at` | `TIMESTAMPTZ` | `(state IN ('pronto','recusado','falhou')) = (finished_at IS NOT NULL)` |

Índices: `(owner_id, created_at DESC, request_id)` (lista, janela de 1 h); parcial `(owner_id) WHERE state IN ('pendente','processando')` (contagem de ativos e reconciliação).

`document_request_content`

| Coluna | Tipo | Restrição |
| --- | --- | --- |
| `request_id` | `UUID` | PK, `REFERENCES document_request ON DELETE CASCADE` |
| `content` | `BYTEA` | `NOT NULL`, `octet_length(content) > 0` |

Invariantes no banco (não só no código):

- **Gatilho de transição** `BEFORE UPDATE ON document_request`: `request_id`, `owner_id`, `filename`, `format`, `size_bytes`, `sha256` e `created_at` são imutáveis; estado terminal é imutável; transições permitidas só as da tabela abaixo; `updated_at` é ajustado para `clock_timestamp()`. `DELETE`/`TRUNCATE` de `document_request` recusados (sem exclusão nesta mudança).
- **Gatilho de restrição adiado** (`CONSTRAINT TRIGGER … DEFERRABLE INITIALLY DEFERRED`) em `document_request` e `document_request_content`: ao fim da transação, pedido terminal não tem linha de conteúdo, e pedido não terminal tem exatamente uma. Isso fecha DOC-ARM-001 no banco: não existe commit de estado terminal com bytes guardados, nem pedido ativo sem bytes.
- **Conferência de integridade**: `sha256(content) = document_request.sha256` e `octet_length(content) = size_bytes`, verificados no mesmo gatilho adiado quando a linha de conteúdo é criada.

Estados e transições:

| De → Para | Quem | Quando |
| --- | --- | --- |
| (novo) → `pendente` | API | envio aceito; mesma transação do job (§3) |
| `pendente` → `processando` | job | início de uma tentativa (`claim`) |
| `processando` → `processando` | job | nova tentativa depois de falha transitória (atualiza `updated_at`) |
| `processando` → `pronto` / `recusado` / `falhou` | job | fim (§5), apagando os bytes na mesma transação |
| `pendente` → `falhou` (`erro_interno`) | job | passo 1 do §5: tentativas esgotadas antes do `claim` (worker morreu antes de marcar `processando`), apagando os bytes |
| `pendente` / `processando` → `pendente` | reconciliação | reenfileiramento: novo `job_id`, `attempt=0`, `requeues + 1` |
| `pendente` / `processando` → `falhou` (`erro_interno`) | reconciliação | `requeues` já em 3 e o pedido de novo sem job ativo |

`processando` não volta para `pendente` por conta própria: a tela mostra "processando" enquanto houver tentativas.

### 3. Envio: pedido e job na mesma transação (DOC-ENV-001, DOC-LIM-001)

A API usa o `lineage_engine` síncrono (em `anyio.to_thread`), não um pool novo. O job é inserido **na mesma conexão psycopg** que o SQLAlchemy já tem em transação:

```python
with engine.begin() as conn:                                   # BEGIN
    repo = DocumentRequestRepository(conn)
    repo.lock_owner(owner_id)                                  # pg_advisory_xact_lock
    repo.check_limits(owner_id, limits)                        # LimiteExcedido → 429
    request_id = uuid4()
    job_id = enqueue_ingestion(conn, request_id)               # INSERT procrastinate_jobs, mesma transação
    repo.create(request_id=…, owner_id=…, filename=…, format=…, data=…, sha256=…, job_id=job_id)
# COMMIT: pedido, bytes e job juntos; NOTIFY da Procrastinate só sai no commit
```

`enqueue_ingestion` (`training_lineage.fila`) faz `fila_app.configure_task(name=TAREFA_INGESTAO, queue=FILA_INGESTAO, lock=f"document_request:{id}", queueing_lock=f"document_request:{id}", connection=conn.connection.driver_connection).defer(request_id=str(id))`. Na API, a `App` usa `SyncPsycopgConnector()` **nunca aberto**: com `connection=` a Procrastinate não toca no pool (confirmado no código: `execute_query_all_with_connection`). Qualquer exceção (inclusive `ConnectorException` do `INSERT` do job) aborta a transação inteira: nem pedido, nem bytes, nem job (cenário 3 de DOC-ENV-001).

Limites, sob `pg_advisory_xact_lock(<classe fixa>, hashtext(owner_id))` para serializar envios concorrentes do mesmo dono:

- envios na janela: `count(*) FROM document_request WHERE owner_id=:o AND created_at > clock_timestamp() - :janela` ≥ `documents_max_per_window` (10) → 429 `limite_de_envios`;
- ativos: `count(*) … WHERE owner_id=:o AND state IN ('pendente','processando')` ≥ `documents_max_active_per_owner` (2) → 429 `ingestoes_simultaneas`.

A contagem vem da própria `document_request` (nada é apagado nesta mudança), sem tabela de eventos à parte. Só envios aceitos contam; 401/403/413/415/429 não gravam nada.

### 4. Corpo, tamanho e formato na API (DOC-ENV-002, DOC-ENV-003; implementação T-029)

- **Corpo bruto, sem multipart**: `POST /documents` com o arquivo como corpo (`Content-Type` qualquer, ignorado na decisão) e o nome no cabeçalho `X-File-Name`, codificado em percent-encoding UTF-8 (RFC 3986). Sem `python-multipart` (hoje só dependência transitiva do `fastapi-users`) e sem spool em disco.
- **Ordem** dentro da rota (que recebe `Request` e não declara corpo, para que as dependências rodem antes de ler qualquer byte): 401 sessão → 403 CSRF (`require_csrf`) → 413 se `Content-Length` > `documents_max_bytes` → 400 `nome_arquivo_invalido` se `X-File-Name` ausente, mal codificado ou recusado por `normalizar_nome_arquivo` → 429 pré-checagem sem trava (evita ler 20 MiB à toa) → leitura de `request.stream()` acumulando até `max + 1` bytes (413 ao passar, inclusive chunked, sem ler o resto) → 415 por `detectar_formato(..., verificar_descompressao=False)` → transação do §3 (repete a checagem de limite sob a trava) → 202 com `DocumentoPedido` (estado `pendente`).
- **Memória**: no máximo `documents_max_uploads_in_flight` (padrão 4) corpos sendo recebidos ao mesmo tempo por processo; acima disso, 503 com `Retry-After`, antes de ler o corpo.
- Corpo das recusas 413/415/429/400 (exceto 401/403, que seguem o padrão atual): `RecusaEnvio` (`{"motivo": "<categórico>"}`), declarado no OpenAPI (ADR-0014).

### 5. Job de ingestão (WRK-JOB-001, WRK-ING-001, DOC-ARM-001; T-028)

- **Nome**: `TAREFA_INGESTAO = "training.documentos.ingerir_pedido"`; fila `FILA_INGESTAO = "documentos"`.
- **Argumentos**: só `{"request_id": "<uuid em texto>"}`. Nada de `owner_id`, nome ou bytes no `args` do job: o job lê tudo do pedido, e o `owner_id` usado na ingestão é sempre o do pedido.
- `lock` e `queueing_lock` = `document_request:<request_id>`: nunca dois jobs do mesmo pedido rodando nem dois esperando.
- **Função** (`apps/worker`, `pass_context=True`, síncrona, executada em thread pela Procrastinate):
  1. Se `context.job.attempts >= TENTATIVAS_INGESTAO` (job retomado de worker que morreu repetidamente): encerra `falhou`/`erro_interno` sem processar, por `repo.finish(..., allow_pending=True)`, que aceita `state IN ('pendente','processando')`. O pedido pode ainda estar `pendente` se o worker morreu antes do `claim` (passo 2); sem isso o `finish` não acharia a linha, o job terminaria e o pedido ficaria preso até a reconciliação. Antes do encerramento também faz `claim`; o fencing por `(job_id, attempt)` continua.
  2. Transação curta — `repo.claim(request_id, job_id=context.job.id, attempt=context.job.attempts)`: `SELECT … FOR UPDATE`; se o pedido for terminal, `job_id` diferente do job corrente ou a tentativa gravada for maior que a recebida, retorna `None` e o job termina sem efeito. Senão, grava a tentativa corrente, passa a `processando` e devolve `PedidoEmProcesso(request_id, owner_id, filename, format, sha256, content)`.
  3. Fora de transação: `detectar_formato(content, filename, limites=…, verificar_descompressao=True)`; `FormatoRecusado(motivo)` → `recusado`/`motivo`. Confere também que o formato detectado é o gravado.
  4. Grava os bytes num diretório temporário privado (`tempfile.TemporaryDirectory`, modo 0700; arquivo 0600) com nome fixo `documento<FormatoDocumento.extensao>`; o nome enviado pelo usuário não vira caminho. Chama `run_bounded` com o alvo `training_worker.isolation:ingest_child`, que cria seus clientes e executa `Ingestor.ingest` completo no filho `spawn`, usando o dono do pedido e `document_id=str(request_id)`. O diretório é removido no `finally`. Nenhum byte do arquivo vai para log.
  5. Classifica (tabela abaixo) e, se terminal, `repo.finish(request_id, job_id=job_id, attempt=attempt, state=state, reason=reason, document_version_id=version)`: numa transação, atualiza o estado **e** apaga `document_request_content`, condicionado a `job_id = :job AND attempt = :attempt AND state = 'processando'` (0 linhas → execução obsoleta, retorna sem apagar bytes ou pedir retry). Só o encerramento do passo 1 usa `allow_pending=True` (`state IN ('pendente','processando')`).
  6. Se transitória com tentativas restantes: `repo.touch(request_id, job_id=job_id, attempt=attempt)`; se retornar `False`, encerra sem retry. Se confirmar a tentativa vigente, levanta `IngestaoTransitoria(categoria)`; os bytes continuam (cenário 2 de DOC-ARM-001).
- **Instância e contenção integrais (Alternativa A, R7–R9)**: cada filho abre e fecha clientes de modelo, Postgres e Qdrant e executa parse/adaptação, chunking, juiz de injeção, embeddings, persistência e indexação. O pai supervisiona o processo inteiro, não somente o parse, com `RLIMIT_DATA` (4 GiB), `RLIMIT_AS` (16 GiB), `RLIMIT_CPU` (300 s), `RLIMIT_FSIZE` (20 MiB) e prazo de relógio de 600 s. Ao vencer o prazo, mata e recolhe o filho. A resposta do filho é JSON limitado a 16 KiB, com códigos/categorias conhecidos ou versão/contagem; não transporta documento, mensagem de exceção ou traceback.
- **Ordem dos limites (R8)**: `WorkerSettings` exige `cpu_seconds < wall_seconds < LEASE_SECONDS`, usando a constante da ingestão, de 900 s; igualdade e inversão são recusadas tanto por construtor quanto pela configuração de ambiente/arquivo. Defaults: 300 < 600 < 900. CPU é consumo de CPU, prazo inclui esperas de rede; a desigualdade configura os tetos e não torna as duas medidas equivalentes. O timeout interno da Docling é separado (300 s, até 1000 páginas e arquivo de 20 MiB).
- **Limitações**: orçamento excedido não prova conteúdo inválido nem indisponibilidade de fornecedor. O filho possui credenciais e acesso aos serviços; `spawn`/RLIMIT não constituem sandbox de rede ou credenciais nem limite agregado de memória do host. A calibração e as provas R7–R9 não garantem suporte ao máximo de páginas; cgroup/container permanece necessário para contenção agregada.

Classificação atual (tabela detalhada em `evidencias/T-028/classificacao-erros.md`):

| Resultado da ingestão | Classe | Estado / motivo |
| --- | --- | --- |
| `IngestionResult` com `chunks` não vazio | fim | `pronto`, `document_version_id` do resultado (reuso de versão incluído) |
| `IngestionResult` com `chunks` vazio e algum chunk bloqueado por `rule_block`/`judge_block` | fim | `recusado` / `injecao_detectada` (com `document_version_id`) |
| `IngestionResult` com `chunks` vazio por outro motivo (ex.: `judge_unavailable`) | fim | `falhou` / `indisponibilidade_temporaria` (com `document_version_id`) |
| `FormatoRecusado(m)` | fim | `recusado` / `m` |
| `IngestionError`: `formato_nao_suportado`, `arquivo_vazio` | fim | `recusado` / mesmo código |
| `IngestionError`: `falha_no_parse` | fim | `recusado` / `arquivo_invalido` |
| `IngestionError`: `documento_sem_texto` | fim | `recusado` / `documento_sem_texto` |
| `IngestionError`: `tabela_excede_teto`, `teto_menor_que_codepoint` | fim | `recusado` / `conteudo_nao_suportado` |
| `IngestionError`: outro código (`dono_invalido`, `tamanho_excedido`, desconhecido) | fim | `falhou` / `erro_interno` |
| `WallTimeExceeded`: prazo integral confirmado pelo supervisor | transitória (`timeout`) | mantém `processando` e bytes; esgotado, `falhou` / `indisponibilidade_temporaria` |
| `ResourceRejected`: CPU, memória, FSIZE, morte indeterminada ou falha de supervisão/IPC | fim (`internal`) | `falhou` / `erro_interno`; sem retry automático |
| `IngestionBusy`, `IngestionLeaseLost` | transitória | — |
| `IngestionStageError` com categoria reconhecida diferente de `internal` e `retryable is True`, ou `retryable is None` e `category` ∈ {`provider`, `timeout`, `storage`} | transitória | — |
| `IngestionStageError` restante (`configuration`, `invalid_output` sem `retryable`, `conflict`, `legacy_insufficient`, …) | fim | `falhou` / `erro_interno` |
| `sqlalchemy.exc.OperationalError`, `psycopg.OperationalError`, `TimeoutError` | transitória | — |
| qualquer outra exceção | fim | `falhou` / `erro_interno` (categoria e tipo no log; nunca mensagem nem traceback com conteúdo) |
| transitória na última tentativa (`context.job.attempts + 1 >= TENTATIVAS_INGESTAO`) | fim | `falhou` / `indisponibilidade_temporaria` |

`WallTimeExceeded` é classificado antes de `ResourceRejected`, de que deriva. Não se deduz OOM/CPU de SIGKILL. `recusado/arquivo_invalido` depende de evidência específica de conteúdo/parse ou validação, nunca apenas de exceder o orçamento integral. Limitação adjacente mantida: a Docling ainda encapsula exceções amplamente como `falha_no_parse` e conserva `PARTIAL_SUCCESS` nessa categoria; a R7 não separou todos os erros ambientais internos do parser.

O "chunks vazio" é desambiguado por `repo.motivo_sem_trechos(owner_id, document_version_id) -> MotivoPedido` (lê `effective_chunk_decision` + `ingestion_audit_event.reason_code` da versão).

Limitação aceita: reenviar o mesmo arquivo depois de `falhou`/`indisponibilidade_temporaria` por juiz indisponível reaproveita a versão `ready` com as mesmas decisões (ING-REC-001); a reclassificação (`Ingestor.reclassify`) fica fora desta mudança.

### 6. Tentativas

- `TENTATIVAS_INGESTAO = 8` execuções no total (a primeira + 7 novas).
- Estratégia (`BaseRetryStrategy` própria em `apps/worker`): só `IngestaoTransitoria` é repetida; espera `min(30 · 2^attempts, 600)` s → 30, 60, 120, 240, 480, 600, 600 (≈ 35 min acumulados). Isso cobre o lease de 900 s da reserva (`IngestionBusy` depois de worker morto) com folga de duas tentativas, e quedas curtas do provedor.
- Um kill pode deixar a reserva ativa até a lease vencer; `IngestionBusy` consome tentativas normais, sem liberação forçada, reinício de contadores ou alteração do fencing. Não se garantem oito timeouts integrais consecutivos: parte das tentativas pode apenas encontrar a reserva ocupada.
- **Repetição do provedor (T-039)**: é por chamada lógica de transporte, separada das oito tentativas do job. `RetryPolicy` usa por padrão três tentativas totais (configuráveis de 1 a 10), espera exponencial inicial de 1 s, teto de 8 s e jitter de até 1 s. Repete HTTP 408/429/500/502/503/504 e falhas reconhecidas de conexão/timeout; demais HTTP 4xx, inclusive 400/402/403, não são repetidos, inclusive depois de um 503. Gemini/embedding usam retry nativo do SDK; juízes LiteLLM usam laço próprio com retry interno desativado. As configurações são `LLM_RETRY_ATTEMPTS`, `LLM_RETRY_INITIAL_DELAY`, `LLM_RETRY_MAX_DELAY` e `LLM_RETRY_JITTER`; attempts=1 desliga repetição. Esperas e chamadas durante a ingestão continuam dentro do prazo integral do filho; esse mecanismo não renova a lease, não reinicia tentativas do job e não aumenta o orçamento de reparo de conteúdo. Esgotado o transporte, a classificação vigente da ingestão determina o resultado ou a repetição do job. A existência dessa política não comprova disponibilidade geral nem transforma a falha histórica Gemini 503 da prova R9 em sucesso.
- Qualquer outra exceção que escape da função (bug ou banco fora do ar no `finish`) deixa o job `failed` na Procrastinate e o pedido não terminal; a reconciliação (§7) o recupera, limitada por `requeues ≤ 3`. Pior caso: `(3 + 1) × 8 = 32` execuções por pedido.

### 7. Reconciliação (WRK-REC-001)

Tarefa periódica `TAREFA_RECONCILIACAO = "training.documentos.reconciliar"`, fila `documentos`, `@app.periodic(cron="* * * * *")` + `queueing_lock="training.documentos.reconciliar"`, prioridade maior que a da ingestão. Em cada execução:

1. **Job travado** (`doing` de worker sem heartbeat): `await app.job_manager.get_stalled_jobs(task_name=TAREFA_INGESTAO, seconds_since_heartbeat=120)` e `retry_job(job)` para cada um. O `attempts` sobe, então o passo 1 do job (§5) encerra o pedido que derruba o worker repetidamente.
2. **Pedido sem job ativo**, numa transação (`training_lineage.documentos.reconciliar_pedidos(conn, max_requeues=3)`):

```sql
SELECT r.request_id, r.requeues FROM document_request r
WHERE r.state IN ('pendente','processando')
  AND NOT EXISTS (SELECT 1 FROM procrastinate_jobs j
                  WHERE j.id = r.job_id AND j.status IN ('todo','doing'))
ORDER BY r.created_at
FOR UPDATE OF r SKIP LOCKED
LIMIT 100
```

   Para cada um: `requeues < 3` → `enqueue_ingestion` dentro de um `SAVEPOINT` (`AlreadyEnqueued` = já existe job esperando: desfaz o savepoint e não cria outro), grava o novo `job_id`, `attempt=0`, `requeues + 1`, `state='pendente'`. `requeues = 3` → `falhou`/`erro_interno` apagando os bytes.

Pedido com job `todo`/`doing` nunca recebe job novo (cenário 2 de WRK-REC-001). Pedido cujo job foi apagado da fila tem `job_id` apontando para nada e é reenfileirado (cenário 1). A comparação é pela PK de `procrastinate_jobs`, sem índice novo no esquema da Procrastinate. O worker é o único que roda a reconciliação; ela não tem efeito na API.

### 8. Esquema da Procrastinate e Alembic

- **Uma cadeia Alembic linear em `packages/lineage`**, aplicada só por `training_lineage.migrate(engine, "head")` (quem aplica: o operador, os fixtures de teste e a prova ponta a ponta; nem a API nem o worker migram ao subir). Ordem:
  - `0007_procrastinate` (`down_revision="0006"`): executa o **`schema.sql` da Procrastinate 3.12.0 copiado para** `training_lineage/migrations/sql/procrastinate-3.12.0-schema.sql`. O migration confere o sha256 do arquivo copiado (`224a8d0f…e98b`) antes de executar e roda o script pelo cursor psycopg cru, sem parâmetros (o SQL tem `%` e várias instruções; o `text()` do SQLAlchemy interpretaria `:nome`). Downgrade: recusa se houver job `todo`/`doing`; senão remove exatamente os objetos criados (tabelas, funções, tipos `procrastinate_*`).
  - `0008_document_request` (`down_revision="0007"`): §2. Downgrade recusa se houver qualquer pedido (dado de usuário, mesmo padrão da `0006`).
- **Nunca** `procrastinate schema --apply` nem `SchemaManager.apply_schema()`: o esquema ficaria fora do controle do Alembic.
- **Por que copiar em vez de ler do pacote instalado**: uma revisão aplicada não pode mudar de conteúdo; lendo do pacote, atualizar a Procrastinate mudaria o que a `0007` cria num banco novo. Um teste da T-028 confere que o arquivo copiado é igual a `SchemaManager.get_schema()` da versão instalada; ao atualizar a biblioteca, esse teste falha e obriga uma revisão nova (`0009_procrastinate_<versão>`) que aplica os `procrastinate/sql/migrations/*.sql` entre as versões, também copiados, respeitando as migrações *pre*/*post* (pre antes de subir o worker novo, post depois que não houver worker antigo).
- **Por que não as revisões `procrastinate.contrib.alembic`**: formam um segundo ramo (`branch_labels=("procrastinate",)`) com 44 revisões e downgrade irreversível; `migrate()` recusa mais de uma head e os testes atuais descem até `base`.
- Comparações de metadados (se surgirem) devem ignorar `procrastinate_*`: essas tabelas não entram em `training_lineage.tables.metadata`.
- **Verificação ao subir o worker**: lê a revisão atual; se não for a head conhecida, recusa iniciar com mensagem sem credencial.

### 9. Pools de conexão

| Processo | Pool | Tamanho padrão | Observação |
| --- | --- | --- | --- |
| API | auth assíncrono (ADR-0017) | 5 + 5 | sem mudança |
| API | `lineage_engine` síncrono | 5 + 10 | passa a atender também `/documents`; sem pool novo |
| API | chat | 4 + 0 | sem mudança |
| API | Procrastinate | 0 | `SyncPsycopgConnector` nunca aberto; `defer` usa a conexão da transação |
| Worker | Procrastinate `PsycopgConnector` (assíncrono) | `min_size=1`, `max_size=WORKER_CONCURRENCY + 2`, mais 1 conexão avulsa do LISTEN | heartbeat, busca e conclusão de job, `get_stalled_jobs`/`retry_job`. `enqueue_ingestion` da reconciliação passa uma `psycopg.Connection` síncrona, que o conector assíncrono executa por um `SyncPsycopgConnector` não aberto (confirmado no código 3.12.0), sem usar este pool |
| Worker | `lineage_engine` síncrono | `pool_size=WORKER_CONCURRENCY + 1`, `max_overflow=0`, `pool_timeout=10` | `claim`/`finish`, a ingestão (`engine.begin()` sequenciais por job) e o passo 2 da reconciliação |

- `WORKER_CONCURRENCY` padrão **1** por processo (Docling é pesado e serializado por instância; escalar é subir mais processos, ADR-0010). A reconciliação divide a vaga com a ingestão; com prioridade maior, roda assim que a ingestão corrente termina.
- Orçamento por instância com os padrões: API 29, worker 6 (3 + 1 do LISTEN + 2 da linhagem) → 35, abaixo do `max_connections=100` padrão do Postgres. A configuração do worker documenta a soma.
- Conexão: a Procrastinate recebe `kwargs` do psycopg montados de `training_lineage.config.database_url()` (`host`, `port`, `dbname`, `user`, `password`, `connect_timeout=5`, `options='-c timezone=UTC'`), sem serializar a URL com senha.
- Desligamento: SIGTERM espera o job corrente (`shutdown_graceful_timeout` não definido); `kill -9` deixa o job `doing` para a reconciliação (§7.1).

### 10. Motivos categóricos expostos

Pedido (`DocumentoPedido.motivo`, gravado em `document_request.reason`):

| Motivo | Estado | Origem |
| --- | --- | --- |
| `formato_nao_suportado` | recusado | conteúdo não é PDF/DOCX/Markdown, ou diverge da extensão |
| `arquivo_vazio` | recusado | zero bytes |
| `pacote_excede_limites` | recusado | DOCX acima de `LimitesDocx` (declarado ou real) |
| `arquivo_invalido` | recusado | DOCX com CRC/compressão inválidos na descompressão real; falha do parser |
| `documento_sem_texto` | recusado | parser não extraiu texto |
| `conteudo_nao_suportado` | recusado | estrutura que o chunker recusa (tabela acima do teto) |
| `injecao_detectada` | recusado | nenhum trecho autorizado, bloqueio por regra ou juiz |
| `indisponibilidade_temporaria` | falhou | transitória esgotada; juiz indisponível para todos os trechos |
| `erro_interno` | falhou | configuração, bug, reconciliação esgotada; CPU/memória/FSIZE ou morte/falha de supervisão sem diagnóstico |

Envio recusado (`RecusaEnvio.motivo`, corpo de 400/413/415/429): `tamanho_excedido` (413), `nome_arquivo_invalido` (400), `formato_nao_suportado`, `arquivo_vazio`, `pacote_excede_limites` (415), `limite_de_envios`, `ingestoes_simultaneas` (429).

Nunca saem trecho do documento, mensagem de exceção, traceback, categoria interna da ingestão nem existência de pedido de outro dono.

### 11. Formato pelo conteúdo e limites do DOCX

`detectar_formato(dados, nome_arquivo, *, limites=LimitesDocx(), verificar_descompressao=False) -> FormatoDocumento`, pura (só biblioteca padrão), em `training_contracts.documentos`. Recusa com `FormatoRecusado(motivo)`:

1. vazio → `arquivo_vazio`;
2. começa com `%PDF-` **e** tem `%%EOF` nos últimos 1024 bytes → PDF;
3. começa com `PK\x03\x04` → candidato a DOCX. **Antes** do `zipfile` (achado S3 da revisão de segurança da T-028), lê o fim do diretório central nos últimos 22 + 65 535 bytes:
   - EOCD = a última assinatura `PK\x05\x06` cujo comprimento de comentário termina exatamente no fim do arquivo; nenhuma assinatura → `formato_nao_suportado` (não é ZIP);
   - assinatura extra depois do EOCD válido (dentro do comentário), nenhum candidato coerente, sentinelas ZIP64 (`0xFFFF`/`0xFFFFFFFF`) sem localizador `PK\x06\x07` imediatamente antes, localizador com disco ≠ 0 ou mais de um disco, registro `PK\x06\x06` fora do lugar ou com tamanho que não termina no localizador → EOCD forjado;
   - com os valores do EOCD (ou do registro ZIP64): total de entradas acima de `max_entradas`, ou tamanho do diretório central acima de `max_entradas × (46 + 1024)` (46 bytes fixos por entrada + teto de 1024 para nome, extra e comentário) → `pacote_excede_limites`. Os limites vêm antes da coerência, para que um valor enorme nunca seja usado;
   - multivolume, entradas no disco ≠ total, `offset + tamanho` do diretório ≠ início do EOCD (ou do registro ZIP64), ou tamanho menor que `46 × entradas` → EOCD forjado;
   - EOCD forjado → `arquivo_invalido` com `verificar_descompressao=True` (worker) e `formato_nao_suportado` no modo declarado (API), porque `MotivoRecusaEnvio`, congelado no G3, não tem `arquivo_invalido`. Pelo mesmo motivo o EOCD ausente continua `formato_nao_suportado` (caso congelado `test_zip_corrompido`), embora o despacho do S3 pedisse `arquivo_invalido`.

   Depois disso o `zipfile` lê o diretório central; exige `[Content_Types].xml` e `word/document.xml`; recusa entrada cifrada (bit 0 do flag) e compressão diferente de *stored*/*deflate* (`formato_nao_suportado`); pelos tamanhos **declarados**: mais de `max_entradas` (1000), soma acima de `max_total_descomprimido` (128 MiB) ou membro acima de 1 MiB com razão descomprimido/comprimido acima de `max_razao` (100), ou parte XML (`.xml`/`.rels`, sem diferenciar maiúsculas) acima de `max_parte_xml` (32 MiB), ou soma das partes XML acima de `max_total_xml` (48 MiB) → `pacote_excede_limites`;
4. com `verificar_descompressao=True` (só no worker): lê cada membro em blocos de 64 KiB contando os bytes reais e para ao passar o declarado ou o total (`pacote_excede_limites`); CRC, *deflate* inválido ou tamanho declarado forjado (o `zipfile` corta no declarado e o CRC falha) → `arquivo_invalido`. Nada é extraído para disco;
5. qualquer outro conteúdo → candidato a Markdown: UTF-8 estrito (BOM aceito), sem caracteres de controle C0 além de `\t \n \r \f`, nem `DEL`;
6. a extensão do nome (sem diferenciar maiúsculas) precisa bater com o formato detectado: `.pdf`, `.docx`, `.md`/`.markdown`; senão `formato_nao_suportado`.

A API chama no modo declarado (barato: não descomprime); o worker chama com `verificar_descompressao=True` antes do Docling, que descomprime por conta própria. A descompressão real tem custo limitado por `max_total_descomprimido` e roda só no worker. Os limites são configuráveis na API e no worker (`LimitesDocx`).

**Padrões pelo custo da árvore XML** (revisão do S3). O Docling abre o DOCX com python-docx/lxml, que monta a árvore inteira de `word/document.xml` e das partes relacionadas (estilos, numeração, cabeçalhos, rodapés, notas). Em texto corrido, a árvore lxml e os objetos que o Docling cria por parágrafo e *run* ocupam de 5 a 10 vezes os bytes do XML. A conta é de ordem de grandeza, não medida. Por isso o limite que importa para memória é o das partes XML, não o total:

| Limite | Padrão | Por quê |
| --- | --- | --- |
| `max_parte_xml` | 32 MiB | um `document.xml` de ~1000 páginas de texto fica entre 10 e 30 MiB; 32 MiB × 5–10 ≈ 160–320 MiB de árvore |
| `max_total_xml` | 48 MiB | documento + estilos/numeração/cabeçalhos; ≈ 240–480 MiB no pior caso, parte do orçamento de memória do filho da ingestão inteira (S1; estimativa, não garantia) |
| `max_total_descomprimido` | 128 MiB (mantido) | o excedente sobre o XML é mídia (imagens já comprimidas, razão ~1), que não vira árvore e custa ~os próprios bytes; o valor está congelado no caso `test_limites_docx_padrao` |
| `max_razao` | 100 (mantido) | XML comum comprime 5–20×; bombas passam de 1000× |
| `max_entradas` | 1000 (mantido) | DOCX real tem dezenas de partes; também limita o diretório central a ~1 MiB pelo EOCD |

Os limites DOCX recusam antecipadamente pacotes acima dos tetos com motivo categórico. O processo filho limita memória, CPU, arquivo e tempo da ingestão inteira (§5); excedê-los é falha de execução pela Alternativa A, não prova de arquivo inválido.

`normalizar_nome_arquivo(nome) -> str`: último componente depois de `/` ou `\`, NFC, remove caracteres das categorias Unicode `Cc`, `Cf`, `Cs`, `Co`, `Zl`, `Zp` (inclui controles bidi e de largura zero), apara espaços e pontos à esquerda, corta em 255 caracteres preservando a extensão; vazio → `ValueError`. É idempotente; o contrato só aceita nomes já normalizados.

### 12. Interface pública que T-028 e T-029 usam

`training_contracts.documentos` (T-027, casos em `packages/contracts/tests/test_documentos.py`, G3):

```python
class EstadoPedido(StrEnum): PENDENTE, PROCESSANDO, PRONTO, RECUSADO, FALHOU  # .terminal, .ativo
class FormatoDocumento(StrEnum): PDF, DOCX, MARKDOWN                           # .extensao
class MotivoPedido(StrEnum): ...                                               # §10
MOTIVOS_RECUSADO: frozenset[MotivoPedido]; MOTIVOS_FALHOU: frozenset[MotivoPedido]
class MotivoRecusaEnvio(StrEnum): ...                                          # §10
class RecusaEnvio(Contrato): motivo: MotivoRecusaEnvio
class DocumentoPedido(Contrato, frozen):
    pedido_id: UUID; nome_arquivo: str; formato: FormatoDocumento; tamanho_bytes: int (>=1)
    estado: EstadoPedido; motivo: MotivoPedido | None; document_version_id: str | None
    criado_em: AwareDatetime; atualizado_em: AwareDatetime (>= criado_em)
class ListaDocumentos(Contrato): documentos: list[DocumentoPedido]  # até 100, mais recentes primeiro
class LimitesDocx(Contrato, frozen): max_entradas=1000; max_total_descomprimido=128*MiB; max_razao=100;
                                     max_parte_xml=32*MiB; max_total_xml=48*MiB
class FormatoRecusado(Exception): motivo: MotivoPedido
def detectar_formato(dados: bytes, nome_arquivo: str, *, limites: LimitesDocx = LimitesDocx(),
                     verificar_descompressao: bool = False) -> FormatoDocumento
def normalizar_nome_arquivo(nome: str) -> str
```

`training_lineage.fila` (T-028):

```python
TAREFA_INGESTAO = "training.documentos.ingerir_pedido"
TAREFA_RECONCILIACAO = "training.documentos.reconciliar"
FILA_INGESTAO = "documentos"
def criar_app_fila(connector: procrastinate.BaseConnector) -> procrastinate.App
def conexao_fila_kwargs(env_file=".env") -> dict[str, object]       # kwargs do psycopg, sem URL
def enqueue_ingestion(connection: sqlalchemy.Connection, request_id: UUID) -> int  # job_id; exige transação aberta
```

`training_lineage.documentos` (T-028; a T-029 usa `create`, `lock_owner`, `check_limits`, `get`, `list`):

```python
class LimitesEnvio: max_per_window: int; window_seconds: int; max_active: int
class LimiteExcedido(Exception): motivo: MotivoRecusaEnvio   # limite_de_envios | ingestoes_simultaneas
@dataclass(frozen=True) class PedidoEmProcesso: request_id; owner_id; filename; format; sha256; content
class DocumentRequestRepository:
    def __init__(self, connection: sqlalchemy.Connection)
    def lock_owner(self, owner_id: str) -> None
    def check_limits(self, owner_id: str, limites: LimitesEnvio) -> None           # levanta LimiteExcedido
    def create(self, *, request_id, owner_id, filename, format, data: bytes, job_id) -> DocumentoPedido
    def get(self, owner_id: str, request_id: UUID) -> DocumentoPedido | None       # None p/ outro dono e inexistente
    def list(self, owner_id: str, *, limit: int = 100) -> list[DocumentoPedido]
    def claim(self, request_id: UUID, *, job_id: int, attempt: int = 0) -> PedidoEmProcesso | None
    def touch(self, request_id: UUID, *, job_id: int, attempt: int = 0) -> bool
    def finish(self, request_id: UUID, *, job_id: int, state: EstadoPedido, reason: MotivoPedido | None,
               document_version_id: str | None, allow_pending: bool = False, attempt: int = 0) -> bool  # apaga os bytes
    def motivo_sem_trechos(self, owner_id: str, document_version_id: str) -> MotivoPedido
def reconciliar_pedidos(connection, *, max_requeues: int = 3, limit: int = 100) -> ResultadoReconciliacao
```

`create` calcula o `sha256` e o tamanho a partir de `data`; quem chama não informa. `get`/`list` filtram por `owner_id` no SQL.

`apps/worker` (T-028): pacote `training_worker`, comando `training-worker` (sobe a `App` com `PsycopgConnector(kwargs=conexao_fila_kwargs())`, registra `TAREFA_INGESTAO` com a estratégia do §6 e `TAREFA_RECONCILIACAO` periódica, `run_worker_async(queues=[FILA_INGESTAO], concurrency=WORKER_CONCURRENCY)`); configuração `WORKER_CONCURRENCY`, `WORKER_DOCX_MAX_ENTRADAS`, `WORKER_DOCX_MAX_TOTAL_BYTES`, `WORKER_DOCX_MAX_RAZAO`.

`apps/api` (T-029): rotas do §4; configurações novas em `ApiSettings`: `documents_max_bytes=20971520`, `documents_max_per_window=10`, `documents_window_seconds=3600`, `documents_max_active_per_owner=2`, `documents_max_uploads_in_flight=4`; `GET` com `Cache-Control: no-store`; `response_model` = `DocumentoPedido`/`ListaDocumentos`, 404 idêntico ao de inexistente. A API não importa `apps/worker`.

## Alternativas consideradas

| Opção | Por que não |
| --- | --- |
| Enfileirar depois do commit do pedido (duas transações) | janela em que o pedido existe sem job; DOC-ENV-001 exige mesma transação; a reconciliação deixaria de ser rede de segurança e viraria caminho normal |
| Pool assíncrono da Procrastinate na API para enfileirar | segunda conexão, fora da transação do SQLAlchemy; não atende DOC-ENV-001 e soma conexões |
| `AsyncSession` do engine de autenticação para o envio | ADR-0017 item 12 reserva esse engine à autenticação; nenhuma transação atravessa os dois engines |
| Bytes na própria linha de `document_request` (`BYTEA` nulável) | listar/consultar carregaria a coluna; apagar seria reescrever a linha; sem invariante simples "terminal ⇒ sem bytes" |
| Bytes em disco ou volume compartilhado | G1 decidiu Postgres; disco exige volume comum entre API e worker e limpeza própria |
| `multipart/form-data` com `UploadFile` | `python-multipart` não é dependência declarada da API (só transitiva); spool em disco acima de 1 MiB; a borda do multipart complica o teto exato de 20 MiB |
| Limite de tamanho num middleware ASGI antes da autenticação (como o do `/chat`) | leria até 20 MiB de cliente sem sessão; na rota, sessão e CSRF rodam antes de qualquer leitura |
| Revisões `procrastinate.contrib.alembic` como segundo ramo | duas heads; `migrate()` recusa; downgrade irreversível quebra os testes que descem a `base` |
| `procrastinate schema --apply` ao subir o worker | esquema fora do Alembic; sem ordem garantida com `0008`; corrida entre processos |
| `migrate()` lendo `schema.sql` do pacote instalado | revisão aplicada mudaria de conteúdo ao atualizar a biblioteca |
| Validação de formato em módulo novo de `packages/ingestion` | a T-028 não pode editar `packages/ingestion`; exigiria mudar o escopo da tarefa. `training_contracts` já tem validadores puros (`validate_canonical_spans`) e é dependência das duas apps |
| Validação de formato duplicada em `apps/api` e `apps/worker`, ou a API importando `apps/worker` | contraria ADR-0010 item 4 e ARQ-APP-001 |
| Repetir qualquer exceção pela `RetryStrategy` | repetiria recusa definitiva (formato, injeção) e gastaria chamadas de modelo; o estado final precisa ser gravado pelo próprio job, que sabe se é a última tentativa |
| `processando` → `pendente` a cada falha transitória | estado oscilando na tela sem informação nova; `pendente` fica reservado a "esperando a primeira execução ou reenfileirado" |
| Limite por usuário com tabela de eventos (como `chat_rate_event`) | redundante: a própria `document_request` registra cada envio aceito e não é apagada nesta mudança |
| Concorrência > 1 por processo do worker | Docling e modelos pesados por execução; escala por processo (ADR-0010) |

## Contratos afetados

`packages/contracts`: módulo **novo** `training_contracts/documentos.py` (§12), com casos em `packages/contracts/tests/test_documentos.py`, escritos antes e parados no G3 (`evidencias/T-027/g3-casos.txt`, falha em `g3-falhando.txt`). Necessário porque:

- ADR-0014: o que cruza a fronteira HTTP (`DocumentoPedido`, `ListaDocumentos`, `RecusaEnvio`) vem de `packages/contracts` e aparece no OpenAPI;
- os estados e motivos são gravados pelo worker, conferidos pelo banco e expostos pela API: uma só enumeração;
- a validação de formato é usada pela API e pelo worker (ADR-0010 item 4).

Nenhum contrato atual é editado; o `__init__.py` só ganha a reexportação dos nomes do módulo novo (pedido do orquestrador na fase 2 da T-027), que também segue importável por `training_contracts.documentos`. Consumidores a avisar: `rag-backend` (T-028, T-029) e, quando existir, `frontend` (tipos do OpenAPI).

## Consequências

- `packages/lineage` passa a depender de `procrastinate` (G1) e ganha `0007`/`0008`; a `apps/worker` herda a dependência. Atualizar a Procrastinate passa a exigir revisão Alembic nova, guardada pelo teste do sha256 do esquema.
- A reconciliação depende do worker estar no ar; sem worker não há processamento nem reconciliação, e os pedidos ficam `pendente` até ele voltar (aceito: é o mesmo modo de falha da fila).
- O pedido nunca é apagado nesta mudança; a janela de 10 envios/h e a lista crescem com o histórico. A lista devolve os 100 mais recentes; paginação fica para quando houver exclusão ou volume.
- Cada job abre clientes de modelo e Qdrant e carrega o Docling; o custo por documento é aceito até haver medida (critério da ADR-0012 item 6).
- Juiz indisponível para todos os trechos deixa o documento `falhou`, e reenviar o mesmo arquivo não resolve sem reclassificação (fora do escopo); registrado para mudança própria.
- Revisão de segurança (`seguranca-llm`) obrigatória na T-028 e na T-029: corpo do usuário, nome do arquivo, descompressão, diretório temporário, logs.

## Decisões e conflitos

- **Dono da implementação da validação de formato**: o delta atribui DOC-ENV-003 à T-028/T-029; este design coloca a função em `packages/contracts` (dono `arquiteto`). Depois do G3, a implementação do módulo `documentos.py` é da T-027 (mesmo papel do pacote), antes de a T-028 começar; a T-028 e a T-029 só a chamam. Registrado para o orquestrador.
- **Escopo da T-028**: precisa editar `packages/lineage/pyproject.toml` (dependência `procrastinate`) e criar `training_lineage/fila.py`, `training_lineage/documentos.py` e `training_lineage/migrations/sql/` — dentro de "packages/lineage (migração aditiva e tabelas do pedido)" lido de forma ampla; o orquestrador confirma ao despachar.
