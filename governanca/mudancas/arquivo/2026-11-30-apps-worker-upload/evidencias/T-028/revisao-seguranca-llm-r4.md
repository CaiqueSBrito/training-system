Revisor: subagente `security-reviewer` (papel `seguranca-llm`), somente leitura, commit 64e554a, 2026-12-02.

# Revisão de segurança (seguranca-llm) da T-028 R4, commit 64e554a

## Veredito: Passou, com ressalvas não bloqueantes

S1 e S2 estão corrigidos, e também os itens que vieram deles (S3 a S7.2). Não achei regressão de segurança nem vazamento entre usuários. Ficaram três ressalvas novas (N1 média, N2 e N3 baixas) e duas residuais informativas. Nenhuma tem a gravidade dos achados que reprovaram a revisão anterior.

Não editei arquivos, não rodei testes, não li o `.env` e não fiz chamadas de rede.

## Conferência dos achados anteriores

| Item | Situação | Onde |
|---|---|---|
| Parse em processo filho com spawn | **Corrigido.** O `ingest_document` inteiro roda no filho, criado com `get_context('spawn')`. | `isolation.py:94-143`, `jobs.py:150-151` |
| RLIMIT e prazo de relógio | **Corrigido.** O filho aplica `RLIMIT_AS`, `RLIMIT_CPU` e `RLIMIT_FSIZE` antes do alvo. SIGXCPU e SIGXFSZ viram `_ResourceSignal`. O pai usa `join(wall_seconds)` seguido de `kill()`. O prazo de 600 s fica abaixo da lease de 900 s. | `isolation.py:58-62`, `:114-118`, `config.py:19-26` |
| Filho morre junto com o pai | **Corrigido.** O filho chama `prctl(PR_SET_PDEATHSIG, SIGKILL)` e confere `getppid()` para cobrir a corrida. A thread que cria o filho fica bloqueada no `join`, então o sinal sai corretamente. O lock do diretório usa fd com CLOEXEC, que o filho não herda, e a limpeza na partida funciona depois de um SIGKILL. | `isolation.py:50-54` |
| Limites da Docling | **Corrigido.** `document_timeout` vai para `PdfPipelineOptions`, e `max_num_pages` e `max_file_size` vão para `convert`. Status diferente de `SUCCESS` vira `falha_no_parse`. | `core.py:89`, `core.py:101-104` |
| Recusa definitiva em estouro | **Corrigido.** `ResourceRejected` vira `RECUSADO/ARQUIVO_INVALIDO` sem nova tentativa. Saída diferente de zero, filho sem resposta ou MemoryError em qualquer ponto da cadeia `__context__` também vira recusa. | `jobs.py:77-78`, `isolation.py:38-45`, `:119-123` |
| Temporários privados com nome fixo | **Corrigido.** O arquivo se chama `'documento'+extensao` dentro de um `mkdtemp` 0700, em raiz própria (lstat, dono, sem link). É aberto com `O_EXCL\|O_NOFOLLOW` e modo 0600. Lock `.live.lock` e limpeza na partida, que preserva jobs vivos. S4 e S5 resolvidos. | `jobs.py:143-148`, `temporary.py:11-67`, `app.py:23-24` |
| S2, reconciliação travada | **Corrigido.** A tarefa não tem mais `lock=`, só `queueing_lock`. Na partida, `recover_stalled_reconciliation` recupera jobs `doing` travados. | `reconciliation.py:10-12`, `:28-36`, `cli.py:14-15` |
| S3, diretório central do ZIP | **Corrigido.** O EOCD/ZIP64 é conferido (entradas, `size_cd`, EOCD único) antes do `ZipFile`. | `contracts/documentos.py:217-256` |
| S6, fencing por `(job_id, attempt)` | **Corrigido.** A coluna `attempt` é monotônica (o gatilho recusa diminuir e zera no reenfileiramento). `claim` recusa `row.attempt > attempt`. `touch` e `finish` filtram por `job_id` e `attempt`. A reconciliação usa o `attempt` da linha. `retry_job_v2` incrementa `attempts`, e por isso a execução zumbi fica cercada. | `0008:25,72-80`, `lineage/documentos.py:93-124,147-148` |
| Conteúdo fora de repr e log | **Corrigido.** `content` tem `field(repr=False)`. O worker registra só categoria e tipo. Erros de `claim`, `touch` e `finish` agora são capturados e viram `JobPersistenceFailure from None`. A comunicação com o filho é JSON com códigos de lista fechada, sem `str(exc)`. O `database_url` vai por pickle no pipe, fora de argv e env. | `lineage/documentos.py:40`, `jobs.py:112-119,159-162`, `isolation.py:65-89` |

## Achados

### N1 — Médio (residual do S1): um usuário consegue ocupar boa parte da única vaga do worker
- **Onde:**
  - `config.py:17` define `concurrency=1`.
  - `config.py:20-23` define CPU de 300 s e prazo de 600 s.
  - A fila é FIFO para todos os donos (`reconciliation.py`/`fila`, sem equidade por dono).
- **Caminho:** o atacante envia documentos montados para chegar ao `document_timeout` ou ao limite de CPU, como um PDF de muitas páginas com OCR ou um DOCX pesado de parsear. Cada job leva cerca de 300 s.
  - Com 10 envios por hora, isso dá cerca de 3000 s de worker por hora, ou ~83% de um worker [INFERÊNCIA: não medido].
  - Duas contas bastam para saturar o worker.
- **Risco:** a ingestão deixa de ficar parada indefinidamente (S1 resolvido), mas ainda dá para atrasá-la muito para os outros usuários.
- **Correção:** equidade por dono na retirada da fila, ou limite de tempo de worker por dono e por janela. Outra opção é calibrar `WORKER_CPU_SECONDS`, `WORKER_WALL_SECONDS` e `WORKER_CONCURRENCY` contra `LimitesEnvio`.

### N2 — Baixo: o limite de XML do DOCX é contornável pelo nome da parte
- **Onde:** `packages/contracts/src/training_contracts/documentos.py:30` e `:283-284`. `max_parte_xml` e `max_total_xml` só valem para nomes terminados em `.xml` ou `.rels`.
- **Caminho:** o python-docx escolhe a classe da parte pelo content type do `[Content_Types].xml` e segue a relação `officeDocument`. Conferi isso em `.venv/.../docx/opc/part.py:185-195`. Assim, uma parte `word/x.bin` com content type de XML principal é parseada como XML.
  - Esse XML só esbarra no total de 128 MiB, que com razão 100 cabe em cerca de 1,3 MiB comprimidos.
  - O `word/document.xml` exigido em `:273` pode ser só um chamariz.
- **Impacto:** limitado. A árvore lxml estoura `RLIMIT_AS` no filho, o que gera `ResourceRejected` e recusa definitiva. É só mais um jeito de gastar o orçamento de N1.
- **Correção:** classificar como XML pelo content type (Default/Override) e não pela extensão, ou aplicar o teto de XML a toda parte que não seja mídia.

### N3 — Baixo: uma execução cercada ainda pede nova tentativa
- **Onde:** `jobs.py:165-168`. O retorno de `touch` é ignorado e `IngestaoTransitoria` é levantada mesmo quando o fencing recusou.
- **Caminho:** um worker zumbi, vivo mas com heartbeat vencido, recebe falha transitória. Como o job foi retomado com o mesmo `job.id`, o `retry_job` do zumbi volta a pôr em `todo` o job que já está `doing` na execução nova.
  - Isso consome tentativas e gera uma terceira execução, que cerca a segunda.
  - Do mesmo jeito, quando o zumbi termina, o `finish_job` da Procrastinate pode marcar o job como `succeeded` com a execução nova ainda rodando. Aí a reconciliação reenfileira o pedido.
- **Impacto:** só trabalho repetido, limitado a 8 tentativas e 3 reenfileiramentos. A reserva da ingestão impede publicação dupla e o estado final continua coerente.
- **Correção:** se `touch` ou `finish` devolver `False`, retornar sem erro.

### I1 — Informativo: o parser nativo ainda roda junto com as credenciais
- **Onde:** `isolation.py:153` (engine com `database_url`) e `:157-159` (`ModelSettings.from_env`, chaves dos provedores e Qdrant).
- O isolamento atual é de recursos, não de privilégio. Uma falha de memória explorável no pdfium ou no docling-parse teria acesso ao papel do banco, que é dono das tabelas (S8), e portanto aos dados de todos os usuários.
- Isso cumpre o S1 como foi pedido ("`ingest_document`, ou ao menos o parse"). Se quiserem separar privilégios, o caminho é só o parse no filho, sem segredos, devolvendo o texto canônico.

### I2 — Informativo: comportamentos que são de funcionamento, não de segurança
- **Restos do S7.1:** erros SQL dentro de `reconcile_database` (`reconciliation.py:22-24`) ainda chegam ao log da Procrastinate. Isso só acontece com bug e não envolve conteúdo de documento.
- **Recusa definitiva de causa ambiental** (`isolation.py:119-120`, `jobs.py:77-78`): o usuário recebe `RECUSADO/arquivo_invalido` também quando o problema é do ambiente. Exemplos:
  - provedor lento além de 600 s;
  - download de modelo maior que `RLIMIT_FSIZE`;
  - OOM-killer por pressão do host;
  - `exit(70)` do prctl.
- **Erros de infraestrutura no filho fora do protocolo** (`isolation.py:84-85`): `create_engine`, `from_env` e o construtor do Qdrant viram `internal`, que não é repetido. No processo do worker, o mesmo erro seria `storage` e teria nova tentativa.

## Riscos verificados sem achado
- **Zip bomb:**
  - O EOCD/ZIP64 é checado antes do `zipfile`, com no máximo 1000 entradas e diretório central limitado.
  - A descompressão real no pai é em blocos de 64 KiB, com teto de 128 MiB e conferência do tamanho declarado.
  - Entradas cifradas e métodos fora de stored/deflate são recusados. O python-docx usa `resolve_entities=False`.
- **Esgotamento de disco:** uma cópia de até 20 MiB por job concorrente, apagada no `finally` e limpa na partida. O filho tem `RLIMIT_FSIZE`. Não encontrei caminho que grave muitos arquivos [INFERÊNCIA].
- **Condições de corrida:**
  - Criação e limpeza do diretório temporário ficam sob `flock` da raiz, e a limpeza pula diretórios com lock vivo.
  - `claim` usa `FOR UPDATE`, e a reconciliação usa `SKIP LOCKED` com savepoint.
  - O gatilho recusa `attempt` diminuindo e reenfileiramento sem `attempt=0`.
- **Vazamento entre usuários:**
  - O `owner_id` vem do pedido gravado.
  - Cada job tem um `mkdtemp` próprio.
  - `motivo_sem_trechos` filtra por dono.
  - O gatilho recusa versão de outro dono.
  - O `document_id` é o UUID do pedido.

## Arquivos revisados
- `apps/worker/src/training_worker/`: `isolation.py`, `jobs.py`, `temporary.py`, `reconciliation.py`, `config.py`, `cli.py` e `app.py`.
- `packages/lineage/src/training_lineage/documentos.py`.
- `migrations/versions/0008_document_request.py`.
- `procrastinate-3.12.0-schema.sql`: `finish_job` e `retry_job_v1/v2`.
- `packages/ingestion/src/training_ingestion/core.py`: `DoclingParser` e `Ingestor`.
- `protocol.py`: `_failure_category` e as classes de erro.
- `packages/contracts/.../documentos.py`: EOCD e `_verificar_docx`.
- python-docx em `.venv`: seleção de parte por content type.
- A revisão anterior `revisao-seguranca-llm.md`.