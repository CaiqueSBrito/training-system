# T-028 — interface proposta para aprovação G3

Status: **Não executado** (produto); casos preparados antes do produto. Esta fase
não implementa o contrato abaixo e não aprova G3. Fonte: `design.md`, §§2–12.

## Módulos de pacote (design §12)

`training_lineage.fila`:

- `TAREFA_INGESTAO = "training.documentos.ingerir_pedido"`;
  `TAREFA_RECONCILIACAO = "training.documentos.reconciliar"`;
  `FILA_INGESTAO = "documentos"`.
- `criar_app_fila(connector: procrastinate.BaseConnector) -> procrastinate.App`.
- `conexao_fila_kwargs(env_file=".env") -> dict[str, object]`.
- `enqueue_ingestion(connection: sqlalchemy.Connection, request_id: UUID) -> int`:
  conexão em transação; mesma conexão psycopg; sem commit/pool próprio. Argumentos
  persistidos somente `request_id` textual; lock e queueing_lock
  `document_request:<uuid>`. API não importa o worker.

`training_lineage.documentos`:

- `DocumentRequestRepository(connection)`; `create(*, request_id, owner_id,
  filename, format, data: bytes, job_id) -> DocumentoPedido`, calculando tamanho
  e sha256 dos bytes; `get(owner_id, request_id)`, `list(owner_id, *, limit=100)`;
  `lock_owner(owner_id)` e `check_limits(owner_id, limites)`.
- `claim(request_id, *, job_id) -> PedidoEmProcesso | None`: terminal/job obsoleto
  não altera nada. `PedidoEmProcesso` tem request_id, owner_id, filename, format,
  sha256 e content. `touch(request_id, *, job_id) -> bool` preserva bytes.
- `finish(request_id, *, job_id, state: EstadoPedido, reason: MotivoPedido | None,
  document_version_id: str | None, allow_pending=False) -> bool`: fencing pelo
  job_id, transação atômica de estado e exclusão do conteúdo; allow_pending só
  para execução esgotada antes do claim. Os testes usam todos os argumentos por
  nome, compatível também com a assinatura posicional do design.
- `motivo_sem_trechos(owner_id, document_version_id) -> MotivoPedido` lê decisões
  reais; não substitui parser/guardrail.
- `LimitesEnvio(max_per_window, window_seconds, max_active)`;
  `LimiteExcedido.motivo` conforme contrato da T-027.
- `reconciliar_pedidos(connection, *, max_requeues=3, limit=100) ->
  ResultadoReconciliacao`: retorno não é acoplado pelos testes; verificam o banco.
  SKIP LOCKED, sem duplicação de todo/doing, reenfileiramento máximo três vezes,
  depois falhou/erro_interno com exclusão dos bytes.

## Worker — concretização dos nomes locais não fixados no design

`training_worker.config.WorkerSettings`:

- Construtor com `database_url: sqlalchemy.URL`, `env_file=".env"`,
  `concurrency=1`, `docx_limits=LimitesDocx()`.
- `WorkerSettings.from_env(env_file=".env")`: lê APP_POSTGRES_* pelo mecanismo
  existente e WORKER_CONCURRENCY, WORKER_DOCX_MAX_ENTRADAS,
  WORKER_DOCX_MAX_TOTAL_BYTES, WORKER_DOCX_MAX_RAZAO. Todos inteiros positivos;
  defaults 1 / 1000 / 134217728 / 100. Não expõe senha em erro/log.

`training_worker.app.create_worker_app(settings, *, engine=None) ->
procrastinate.App`: fábrica real, registra as duas tarefas e valida revisão
0008 sem migrar automaticamente. Engine opcional permite compartilhar o engine
real descartável dos testes; sem engine cria o pool especificado no design.
Conector PsycopgConnector para o banco de settings, aberto pelo contexto
`async with app.open_async()`. O processo de teste chama `run_worker_async` com
fila documentos, concorrência 1 e `wait=False`, para drenar somente jobs vencidos
sem manter processo ocioso. O comando de produto futuro é `training-worker`;
nenhum entrypoint sem implementação foi instalado nesta fase.

`training_worker.jobs`:

- `TENTATIVAS_INGESTAO = 8`, `IngestaoTransitoria(categoria)` e estratégia real
  registrada em `app.tasks[TAREFA_INGESTAO].retry_strategy`. Exercita
  `get_retry_decision(exception=…, job=procrastinate.jobs.Job(...))`.
- Job registrado em `app.tasks[TAREFA_INGESTAO]`: função síncrona
  `func(context: procrastinate.JobContext, *, request_id: str)`. Usa a função real
  `training_ingestion.ingest_document` com owner do pedido. Somente erro transitório
  é repetido (30,60,120,240,480,600,600 s); na última tentativa encerra e limpa.
- Job periódico registrado em `app.tasks[TAREFA_RECONCILIACAO]`: função assíncrona
  `func(timestamp: int)`, sem contexto adicional obrigatório, cron `* * * * *`,
  prioridade superior à ingestão e queueing_lock do nome da tarefa. Primeiro
  recupera jobs doing sem heartbeat há 120 s pelo job_manager real; depois chama
  reconciliação em transação. O timestamp é o argumento injetado pela Procrastinate.

## Migrações e invariantes

`0007` após `0006`: esquema copiado em
`training_lineage/migrations/sql/procrastinate-3.12.0-schema.sql`, SHA-256
`224a8d0fcaf5ff862aa7d9149169a1733687cf90a3b2494c630ae6d7a500e98b`.
`0008` após `0007`: document_request e document_request_content conforme design.
Downgrade de 0008 recusa qualquer pedido, inclusive terminal; 0007 recusa jobs
ativos. Upgrade/downgrade vazio preserva contas e versões anteriores. Banco impõe
integridade dos bytes/sha/tamanho e exclusão no estado terminal por trigger adiado,
limite de requeues e imutabilidade; testes não dependem dos nomes dos triggers.

## Ambiente e fronteiras dos testes

Postgres: banco `test_worker_*` ou `test_t028_migration_*` criado de template0 e
removido no finally, sem alterar o banco compartilhado. Qdrant: container exclusivo
`test-t028-qdrant-*`, imagem local já existente v1.20.2, porta efêmera, sem volumes;
só esse container é removido. Falta de ambiente é Bloqueado, nunca skip/Passou.

Dublê ExternalModels, definido no próprio teste: substitui apenas GeminiModels
(API externa de embeddings/juiz), incluindo exceções da fronteira externa; nenhum
Ingestor, Docling, chunker, protocolo, repositório, fila ou índice é substituído.
Nenhum modelo externo real é chamado. O runner de subprocesso fica no arquivo de
teste e não é implementação do worker. Testes diretos usam JobContext/Job reais;
a prova de persistência e de retry também executa processos Procrastinate reais.

## Matriz de casos

| Requisito | Casos (prefixo do nome pytest e cenário) |
| --- | --- |
| DOC-ARM-001 | transient_keeps_bytes (7 tentativas), last_transient_deletes_bytes, permanent_no_retry_sanitized, injection_refusal_clears_content, exhausted_before_claim, terminal_before_claim_and_obsolete_job; downgrade_0008_refuses_any_user_request; database_rejects_inconsistent_commit (11 mutações); terminal_immutable_and_bytes_cannot_return |
| WRK-JOB-001 | durable_across_stopped_worker (processos distintos, enqueue parado), retry_strategy_only_transient, retry_queue_persisted_until_final (8 execuções reais, agenda antecipada só no PG descartável), transient_keeps_bytes, last_transient_deletes_bytes, permanent_no_retry_sanitized, exhausted_before_claim (pendente/processando), terminal_before_claim_and_obsolete_job, enqueue_rolls_back_with_request; configuração (defaults/env/12 inválidas), startup_refuses_old_revision; linear_head_and_frozen_schema, upgrade_downgrade_empty_preserves_0006, downgrade_0007_refuses_active_queue (todo/doing) |
| WRK-ING-001 | reuse_version_chunks_points_and_chat_scope: mesma versão, mesmos IDs de chunks e pontos, owner real nos payloads, escopo real da T-025 disponível ao dono e vazio a outro; durable_across_stopped_worker também verifica owner da versão |
| WRK-REC-001 | no_duplicate_active_job (todo/doing), requeue_missing_bounded_and_fenced (pendente/processando, 3 reposições e quarta ausência terminal), requeued_request_is_processed, concurrent_reconcilers_single_job, periodic_registration_and_stalled_heartbeat (recuperação pelo job_manager e attempts=8 antes do claim) |
| DOC-ENV-003 | worker_refuses_before_ingestion (executável renomeado, zip altamente comprimido, CRC inválido que passa na checagem declarada), worker_uses_configured_zip_limits; nenhum documento/ponto criado na recusa |

A integração acima verifica o escopo de documentos usado pelo chat e os payloads
com origem na versão; a chamada HTTP completa com fontes de chat é a prova ponta
a ponta da T-029, conforme divisão da mudança. Não se alega execução dessa prova.

## Dependências nesta fase

`apps/worker` declara procrastinate==3.12.0 e contratos/linhagem/ingestão do
workspace. Só __init__.py documental foi criado no pacote de produto. A declaração
de procrastinate em packages/lineage, seus módulos, migrações e CLI ficam para a
construção após G3; o workspace já disponibiliza a biblioteca para escrever casos.
`uv lock` e `uv sync --all-packages`: Passou. Nenhuma versão existente foi atualizada;
entraram asgiref 3.13.0, croniter 7.0.0, psycopg-pool 3.3.3 e procrastinate 3.12.0;
tzdata já estava no lock e foi instalado como transitiva. Carência mantida no
pyproject raiz e no lock, sem override. G3 e G4 continuam pendentes do humano.
