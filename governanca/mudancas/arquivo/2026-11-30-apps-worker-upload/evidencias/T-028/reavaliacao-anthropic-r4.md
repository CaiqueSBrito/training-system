# Reavaliação independente (Anthropic) — T-028 R4 (`2026-11-30-apps-worker-upload`)

- **Tarefa**: T-028 — criar a `apps/worker` com a fila e o job de ingestão
- **Autor**: `openai` (`rag-backend`, dispatch `ctx_9628eafe865a`)
- **Revisor**: `anthropic` (Claude Code, Opus 5.5; task `task_a6eb2f50acd6`, dispatch `ctx_2080ef7b3893`)
- **Commit reavaliado**: `64e554a` ("isola o parse em processo filho e reforça fencing e temporários")
- **Base**: `revisao-anthropic.md` (A1–A6) e `revisao-seguranca-llm.md` (S1–S8) sobre `755077b`; `relatorio-r4.txt`, `pytest-r4.txt` e as três focais R4
- **Modo**: somente leitura. Este arquivo é o único escrito no repositório. Sem commit.

## Veredito

**Ajustes necessários.** Há dois achados bloqueantes novos, ambos introduzidos pela correção do S1.

- **A1 corrigido de fato.** O nome temporário agora é fixo.
- **S2 corrigido de fato.** A reconciliação não usa mais `lock` e há recuperação na partida.
- **Fencing por `(job_id, attempt)`, `repr=False`, temporários privados e errno explícito: conformes.**
- **S1: o mecanismo existe** (processo filho com spawn, `RLIMIT_AS`/`CPU`/`FSIZE`, prazo com kill, limites da Docling), **mas não está correto**:
  - **R4-1 (bloqueante, alto):** com o padrão `WORKER_MEMORY_BYTES=4 GiB`, o parse de PDF da Docling aborta dentro do filho. Todo PDF termina `recusado/arquivo_invalido`. Reproduzido com o `run_bounded` real e a fixture do próprio repositório. Nenhum teste da R4 leva PDF ou DOCX ao filho.
  - **R4-2 (bloqueante, médio):** o filho reduz toda exceção crua fora das classes da ingestão a `internal` definitivo. `OperationalError`, `ConnectionError`, `TimeoutError` e os errnos de recurso perdem o tratamento transitório decidido pelo humano e registrado em `classificacao-erros.md:54-56`.

Corrigidos R4-1 e R4-2, cada um com seu caso novo, o veredito passa a **aprovado**. A revisão `seguranca-llm` continua necessária e não está coberta aqui.

## Execução nesta reavaliação

### 1. Testes focais do worker (uma vez)

```
GEMINI_API_KEY= OPENROUTER_API_KEY= uv run pytest -q -p no:cacheprovider apps/worker/tests \
  packages/ingestion/tests/test_docling_limits_r4.py \
  packages/ingestion/tests/test_classificacao_falhas.py \
  packages/lineage/tests/test_worker_migrations_t028.py
145 passed in 119.09s
```

- **Status: Passou.** Postgres e Qdrant locais do `infra` estavam saudáveis.
- Inclui os dois cenários do S2 (`test_R4_reconciliation_recovered_at_startup_without_execution_lock[False|True]`), que falharam na suíte R4 e agora passam sobre `64e554a`.
- O `pytest` não alterou nenhuma evidência versionada (A6 conferido).
- Durante a execução surgiram mudanças em `packages/retrieval/README.md`, `apps/api/tests/test_api_documentos_seguranca.py` e `infra/tests/`. Esses caminhos estão fora dos testes rodados; as mudanças vêm de outros agentes em paralelo, não desta revisão.

### 2. Sondagem do limite de memória (fora do repositório)

Os scripts ficaram no diretório temporário da sessão. A fixture usada foi `packages/ingestion/tests/fixtures/study.pdf`.

| Sondagem | Limite | Resultado |
| --- | --- | --- |
| `DoclingParser().parse` direto, com `RLIMIT_AS` e uma thread nativa, como no `_child` | 4 GiB | `cannot allocate memory for thread-local data: ABORT`, exit 127 |
| Mesma, sem limite efetivo | 64 GiB | `OK` em 8,9 s, `ru_maxrss` ≈ 2520 MiB |
| `training_worker.isolation.run_bounded` real, `WorkerSettings` padrão | 4 GiB | `ResourceRejected` em 5,3 s |
| `run_bounded` real | 64 GiB | `{'ok': True}` em 9,4 s |

- **Status: Passou** (o defeito R4-1 se reproduz).
- Ressalva: esta máquina tem CUDA. Na sondagem de 4 GiB, a inicialização do torch registra "out of memory" no `cudaGetDeviceCount`. Num host sem GPU o espaço virtual pode ser menor, mas o pico residente (~2,5 GiB) por si só já deixa pouca margem sob 4 GiB de espaço virtual com torch carregado.

### 3. Casos congelados

`sha256sum` dos quatro arquivos de `casos_aprovados` (`T-028.md:12-16`):
- `conftest.py 76e95dfe…`
- `test_worker_config.py 7893e1ed…`
- `test_worker_documentos.py 8d1a1f0c…`
- `test_worker_migrations_t028.py ed2019c2…`

Os quatro conferem, iguais a `casos-intactos-r4.txt`. `git diff 64e554a` está vazio em `apps/worker`, `packages/ingestion` e `packages/lineage`. **Status: Passou.**

## Achados

### R4-1 — Bloqueante (alto): o orçamento padrão de memória recusa todo PDF

**Onde:**
- `apps/worker/src/training_worker/config.py`: `memory_bytes = 4*1024**3`. `.env.example` usa `WORKER_MEMORY_BYTES=4294967296`.
- `isolation.py:58`: `RLIMIT_AS` aplicado antes de importar a Docling e o torch.
- `isolation.py:119-120`: término anormal vira `ResourceRejected`.
- `jobs.py:77-78`: `ResourceRejected` vira `recusado/arquivo_invalido`, definitivo.

**Efeito:** um PDF legítimo e pequeno (a fixture do próprio pacote) é recusado como "arquivo inválido", sem nova tentativa. O motivo é falso, o mesmo tipo de defeito do A1. O `relatorio-r4.txt` diz que "uma thread por biblioteca numérica no filho contém o espaço virtual", mas isso não basta (sondagem acima).

**Por que a suíte não pegou:** todos os casos do worker que chegam ao filho usam Markdown (`CONTENT` de `test_worker_documentos.py`). O único PDF do worker (`test_worker_documentos.py:243`) é recusado antes, por formato. Não há DOCX real indo ao filho. A prova "comparação do caminho filho com `ingest_document`" (`test_worker_security_r4.py:36`) também é só Markdown.

**Correção (dono: rag-backend):**
- Calibrar o padrão de `RLIMIT_AS` medindo o pico da Docling com o torch carregado, ou trocar o limite de espaço virtual por um limite de memória residente/cgroup (`memory.max`), que mede o que importa.
- Casos novos: um PDF e um DOCX reais (as fixtures de `packages/ingestion/tests/fixtures/`) passam pelo worker com os limites padrão e terminam `pronto`.

### R4-2 — Bloqueante (médio): o filho apaga a classificação transitória de erros crus

**Onde:** `isolation.py:84-85`. Qualquer exceção que não seja `IngestionStageError`, `IngestionError`, `IngestionBusy`, `IngestionLeaseLost` ou memória vira `{'stage': 'internal', 'retryable': False}`.

**Caminhos reais que levantam exceção crua dentro do filho:**
- `protocol.py:88`: `self._write(... repo.reserve ...)` fica fora do `try` que embrulha em `IngestionStageError` (`protocol.py:95-111`). Um `OperationalError` de Postgres indisponível ou com timeout de conexão (`connect_timeout: 5`, `isolation.py:154`) sai cru.
- `indexing.py:223`: `IndexingPipeline.__init__` chama `ensure_collection()` na rede do Qdrant, em `isolation.py:160`, antes de qualquer embrulho.
- `protocol.py:80`: `path.open` com `OSError` de recurso (`EMFILE`/`ENFILE`/`EIO`).

**Efeito:**
- Antes da R4 esses erros chegavam ao pai e `classificar_falha` os tratava como `storage`/`timeout` transitórios. A tabela aprovada diz o mesmo para o caso "sem wrapper" (`classificacao-erros.md:54-56`).
- Agora uma oscilação do Postgres ou do Qdrant encerra o pedido como `falhou/erro_interno`, sem nova tentativa.
- Os ramos `TimeoutError`, `ConnectionError`, `OperationalError` e errno de `jobs.py:98-106` ficaram mortos para erros da ingestão. Só valem para erros do próprio pai (gravação do temporário, `motivo_sem_trechos`).
- Os testes de errno da R4 (`test_worker_security_r4.py:151-161`) chamam `classificar_falha` direto no pai e não exercitam o caminho do filho.
- Isso contraria a decisão do humano ("Cada erro deve ter um tratamento devido e seu código correspondente").

**Correção:**
- No `_child`, mapear exceções cruas pela mesma tabela: categoria e `retryable` calculados no filho, sem texto, e reconstruídos no pai como `IngestionStageError(categoria, retryable=...)`.
- Ou transportar um código fechado do tipo (`timeout`/`connection`/`db_operational`/`errno:<n>`) e reconstruir a exceção no pai.
- Caso novo: banco ou Qdrant inacessível no filho → `IngestaoTransitoria`, nunca `erro_interno` na primeira tentativa.

### R4-3 — Médio, não bloqueante (requer decisão): prazo e CPU cobrem a ingestão inteira, não só o parse

**Onde:** `isolation.py:146-170`. O filho executa `Ingestor.ingest` completo: parse, chunking, injeção com chamada de modelo por trecho, embeddings e indexação no Qdrant, sob `wall_seconds=600` e `RLIMIT_CPU=300`.

**Efeito:**
- Um documento legítimo grande, ou um provedor lento (transitório), estoura o prazo.
- O pedido termina `recusado/arquivo_invalido` definitivo, com motivo falso.
- O filho morto no meio deixa a reserva da ingestão em fase não `ready` até a lease (900 s) vencer. Reenviar o mesmo arquivo nesse intervalo dá `IngestionBusy`.

A revisão de segurança aceitava "`ingest_document`, ou ao menos o parse". O relatório reconhece a escolha ("não se afirma indisponibilidade de provedor"), mas não mede o prazo contra o tamanho máximo aceito (1000 páginas).

**Sugestão:**
- Limitar só o parse no filho, com prazo próprio, e manter o resto no pai sob a lease.
- Ou tratar o estouro de prazo depois do parse como transitório.
- Registrar a decisão em `design.md`.

### R4-4 — Nit: conteúdo de outra tarefa no commit da T-028

`64e554a` acrescenta `API_CSRF_SECRET` (T-037) em `.env.example`, sob `Refs: T-028`. É inofensivo, mas mistura rastreabilidade. Registrar na T-037 ou separar no próximo commit.

### R4-5 — Observações (sem ação nesta tarefa)

- **Zumbi e o `finish_job` da Procrastinate.** A cerca `(job_id, attempt)` protege o pedido, porque o `retry_job_v2` incrementa `attempts` (`procrastinate-3.12.0-schema.sql:415`). Mas uma execução zumbi que termine normalmente ainda chama o `finish_job` do mesmo `job.id` e pode marcar `succeeded` o job que a nova tentativa está executando. A reconciliação então reenfileira um pedido `processando`. O desperdício é limitado por `requeues ≤ 3` e pela reserva da ingestão; o estado do pedido continua correto.
- **Temporários da Docling no filho.** `TMPDIR` não aponta para `WORKER_TMPDIR`. Se algum backend da Docling gravar temporário, ele vai para o TMP do sistema. Não verificado.
- **Motivo dos 4 skips fora da evidência.** `pytest-r4.txt` foi gerado sem `-rs`. O motivo só se confirma no código: `pytest.skip('sem GEMINI_API_KEY')` em `packages/ingestion/tests/test_indexing.py:228,342,484,580`. Recomenda-se `-rs` nas próximas provas.

## Conferência dos itens do despacho

| Item | Resultado | Onde |
| --- | --- | --- |
| A1 — nome longo | **Corrigido** | `jobs.py:145`: caminho `documento` + extensão detectada. O nome do usuário não entra no filesystem. Caso `test_R4_fixed_filename_accepts_long_multibyte_name` (`'ç'*200+'.md'` → `pronto`) passou nesta execução. |
| S1 — processo filho com limites e prazo | **Mecanismo presente, defeituoso (R4-1, R4-2, R4-3)** | `isolation.py:94-143`: `spawn`, pipe só de leitura no pai, `join(wall_seconds)` com `kill`/`join`, saída anormal → `ResourceRejected`, resposta lida com teto de 16 KiB. `_child` aplica `PR_SET_PDEATHSIG=SIGKILL` com checagem de `getppid`, `RLIMIT_AS/CPU/FSIZE` e handlers de `SIGXFSZ`/`SIGXCPU`. A resposta é JSON por código, sem texto da exceção. Os quatro estouros (`wall`, `memory`, `cpu`, `file`) passaram. |
| S1 — Docling limitado | **Conforme** | `core.py`: `document_timeout` em `PdfPipelineOptions`, `max_num_pages` e `max_file_size` em `convert(...)`, validados como inteiros positivos. `PARTIAL_SUCCESS` → `falha_no_parse`. `test_docling_limits_r4.py` passou. |
| S2 — reconciliação travável | **Corrigido** | `reconciliation.py:11-12`: sem `lock`. O `queueing_lock` só é único em `todo` (`schema.sql:107`), então um job `doing` órfão não bloqueia o periódico nem o `fetch`. `cli.py`: `recover_stalled_reconciliation` antes de `run_worker_async`. Kill real com SIGKILL (`test_worker_reconciliation_kill_r4.py`) e os dois cenários de partida passaram. |
| Fencing por `(job_id, attempt)` | **Conforme** (R4-5) | `documentos.py`: `claim` recusa `attempt` menor que o gravado; `touch` e `finish` filtram por `attempt`. A reconciliação usa o `attempt` vigente e zera ao trocar de job. A `0008` tem CHECK `attempt >= 0`, gatilho que recusa regressão de `attempt` e exige `attempt = 0` no reenfileiramento. `tables.py` está igual. A edição da `0008` no lugar foi decisão registrada (`T-028.md`, "attempt entra editando a 0008 no lugar"). Caso `test_R4_attempt_fencing_and_content_repr` passou. |
| Temporários privados | **Conforme** (R4-5) | `temporary.py`: raiz criada 0700, recusa link (`lstat`) e outro UID. `flock` da raiz para criar e limpar; `flock` por job mantido até o fim do `rmtree`. A limpeza da partida (`app.py`) pula jobs vivos, apaga links sem seguir e usa `rmtree`. Arquivo 0600 com `O_EXCL\|O_NOFOLLOW`. Caso `test_R4_tmpdir_private_stale_removed_active_preserved` passou. |
| errno | **Conforme no pai e em `protocol.py`; perdido no filho (R4-2)** | `protocol.py:491-499` e `jobs.py:103-107`: transitório só para `ConnectionError`, `OperationalError` e `EIO`/`ENOSPC`/`EAGAIN`/`EMFILE`/`ENFILE`. `PermissionError` (`conflict`) vem antes. |
| `repr` | **Conforme** | `PedidoEmProcesso.content = field(repr=False)`, coberto por teste. O log do pai registra só categoria e tipo. `JobPersistenceFailure` sai `from None`. O caso com gatilho que levanta `DETAIL` sentinela passou. |
| A2/A3/A5/A6 | **Conformes** | A2 coberto pela tabela de errno. A3: comentário restrito a `IngestionStageError` (`jobs.py:52`). A5 no README. A6: diagnóstico grava em `tmp_path`, confirmado pelo `git status` sem mudança em `evidencias/` depois do pytest. |
| Sem mock em produto | **Conforme** | O filho monta `IndexingPipeline`, `QdrantIndex`, `DoclingParser` e `Ingestor` reais. A fábrica de modelos é passada pelo caminho de importação (produção: `GeminiModels`). Os dublês (`ExternalModels`, `MemoryModels`, `resource_probe`) ficam só em `apps/worker/tests`. |
| Casos congelados | **Intactos** | sha256 conferidos acima. |

## Classificação das 2 falhas e dos 4 Não executado da suíte R4

- **`test_C13_repairs_projection_twice_and_reuses_point_ids` → Falhou, pré-existente: bem classificado.** A mesma falha aparece no baseline `f17a7b7` (`pytest-baseline-C13.txt`, `baseline-C13-causa.txt`), e a R4 não a altera. Continua pendente fora desta tarefa: a expectativa antiga ignora o `decision_revision` do ponto inicial.
- **`test_R4_reconciliation_recovered_at_startup_without_execution_lock` → Falhou na suíte: bem classificado.** A falha era do preparo SQL do próprio teste novo (bind `:0` e depois tipos ambíguos, `pytest-focal-r4-s2.txt`), não do produto. A correção depois da suíte tocou só o teste (`alteracoes-apos-suite-r4.json`, `produto_alterado_apos_suite: false`). A focal `pytest-focal-r4-s2-r2.txt` (2 passed) e esta reavaliação (145 passed) confirmam. A suíte R4 continua **Falhou** no total, como o relatório diz, sem alegar regressão verde.
- **4 skipped → Não executado (sem APIs reais): bem classificado.** São os testes de `test_indexing.py` que exigem `GEMINI_API_KEY`, vazia de propósito na prova. Não foram apresentados como Passou. Só falta o motivo impresso (`-rs`), ver R4-5.
- **Ressalva:** a classificação está correta, mas a suíte não exercita PDF nem DOCX pelo filho. Por isso o "S1 — Passou nos casos offline" do relatório não sustenta WRK-ING-001 para esses formatos (R4-1).

## Fora do escopo

S3 (pré-checagem do ZIP, com o arquiteto), S8 (papéis de banco, mudança de deploy), referências de evidência no frontmatter (A4, coordenador), revisão `seguranca-llm` da R4 e gate G4.
