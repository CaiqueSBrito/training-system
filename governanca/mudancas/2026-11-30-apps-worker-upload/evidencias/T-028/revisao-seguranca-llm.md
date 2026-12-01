Revisor: subagente `security-reviewer` (papel `seguranca-llm`), somente leitura, commit 755077b, 2026-12-01.

# Revisão de segurança (seguranca-llm) da T-028, commit 755077b

## Veredito: **reprovado**

O isolamento por dono, o fencing básico, a remoção dos bytes no Postgres, o limite da reconciliação, as defesas contra bomba de zip e XML no DOCX e os logs sem conteúdo estão corretos. A reprovação vem de dois problemas da própria T-028:

- **S1 (alto):** não existe limite de tempo, páginas ou memória no parse do Docling, e o PDF chega lá quase sem conferência.
- **S2 (médio):** uma queda do worker no meio da reconciliação pode travá-la para sempre.

Os dois ficam expostos assim que a T-029 ligar o `POST /documents`. O achado A1 da revisão funcional (nome de arquivo longo) também continua aberto e reaparece aqui como S4.

Não editei arquivos, não rodei testes, não li o `.env` e não fiz chamadas de rede. Conferi defaults da Docling e da Procrastinate lendo o código instalado em `.venv`.

## Achados

### S1 — Alto: parse do Docling sem limite de tempo, páginas, memória ou isolamento
**Onde:**
- `apps/worker/src/training_worker/jobs.py:116-127`: chama `detectar_formato` e depois `ingest_document` no próprio processo do worker, sem prazo.
- `packages/contracts/src/training_contracts/documentos.py:264`: o PDF só é conferido por `%PDF-` no início e `%%EOF` no fim.
- `packages/ingestion/src/training_ingestion/core.py:86-99`: monta `PdfPipelineOptions(enable_remote_services=False)` e chama `convert(...)`.
  - Na Docling instalada, `document_timeout` tem default `None`, `do_ocr` tem default `True` e `max_num_pages` tem default `sys.maxsize`.
- `config.py` usa `WORKER_CONCURRENCY=1` por padrão.
- `cli.py` faz o SIGTERM esperar o job sem prazo.

**Caminho de ataque:** um usuário autenticado envia um PDF de até 20 MiB com milhares de páginas de imagem (OCR), MediaBox gigante ou streams que expandem muito.
- A ingestão roda por horas ocupando a única vaga do worker, e a fila é FIFO entre todos os usuários.
- Se a lease de 900 s expirar, vem `IngestionLeaseLost`, tratado como transitório, e o trabalho repete até 8 vezes.
- Se o processo morrer por falta de memória, o job travado é retomado até 8 vezes. Cada queda derruba também os outros jobs do processo quando a concorrência é maior que 1.
- No DOCX, o limite padrão ainda permite `word/document.xml` de até 128 MiB com razão de 100. A árvore lxml e o documento da Docling disso chegam a vários GiB.
- O parser nativo (docling-parse/pdfium) roda dentro do processo que guarda as credenciais do banco e as chaves dos provedores.

**Risco:** um único usuário, dentro do limite de 2 ingestões ativas e 10 envios por hora, deixa a ingestão parada para todos. Um arquivo venenoso derruba o worker repetidas vezes.

**Correção:**
1. Rodar `ingest_document`, ou ao menos o parse, num processo filho iniciado por spawn, com `RLIMIT_AS`, `RLIMIT_CPU` e `RLIMIT_FSIZE` e prazo de relógio com kill.
2. Classificar estouro de prazo ou de memória como recusa definitiva (`conteudo_nao_suportado` ou `arquivo_invalido`). Hoje `TimeoutError` cai como transitório em `jobs.py:93-94`, então um timeout simples repetiria 8 vezes.
3. Com aprovação humana, porque o WRK-ING-001 congela o parse: passar `document_timeout`, `max_num_pages` e `max_file_size` à Docling (`PARTIAL_SUCCESS` já vira `falha_no_parse`).
4. Reduzir os limites padrão do DOCX (total e tamanho por parte XML), calibrando pelo custo da árvore XML e não só pelos bytes.

### S2 — Médio: a reconciliação pode travar para sempre
**Onde:** `apps/worker/src/training_worker/reconciliation.py:10-12` registra a tarefa com `lock=TAREFA_RECONCILIACAO`. Já a recuperação de jobs travados em `reconciliation.py:14-15` só procura `task_name=TAREFA_INGESTAO`.

**Caminho:** o worker morre (kill -9, falta de memória ou queda do host) enquanto o job de reconciliação está `doing`. A partir daí:
- Esse job fica `doing` para sempre. A Procrastinate 3.12 só remove o registro do worker morto (`worker.py:481-483`) e não recupera o job.
- O `procrastinate_fetch_job_v2` (`procrastinate-3.12.0-schema.sql:240-262`) não entrega job `todo` cujo lock pertence a um job `doing`.
- O `queueing_lock` faz o agendador periódico receber `AlreadyEnqueued` a cada minuto.

**Risco:** a reconciliação nunca mais roda.
- Jobs de ingestão de workers mortos ficam `doing` e os pedidos ficam `processando` para sempre.
- Cada pedido preso ocupa uma vaga das 2 ingestões ativas do dono. Depois de duas quedas assim, o usuário recebe 429 `ingestoes_simultaneas` permanentemente.
- S1 torna essas quedas provocáveis por um atacante.

**Correção:** remover `lock=` da tarefa de reconciliação. O `queueing_lock`, o `FOR UPDATE ... SKIP LOCKED` e o `retry_job` idempotente já evitam duplicidade. Como alternativa, recuperar jobs travados de `TAREFA_RECONCILIACAO` na partida do worker. Caso de teste: matar o worker durante a reconciliação e conferir que a próxima execução roda.

### S3 — Médio: o diretório central do ZIP é lido inteiro antes do limite de entradas
**Onde:** `packages/contracts/src/training_contracts/documentos.py:201` (`zipfile.ZipFile(...)` e `infolist()`). A checagem `len(entradas) > max_entradas` só vem em `:212`.

**Caminho:** um `.docx` de 20 MiB pode ter cerca de 446 mil entradas mínimas de diretório central (46 bytes mais 1 de nome).
- O `zipfile` lê o diretório central inteiro e cria um `ZipInfo` por entrada antes de qualquer limite, mais o set de nomes.
- Estimativa: cerca de 200 MB e alguns segundos de CPU por arquivo [INFERÊNCIA: não medido].
- Isso acontece no worker e também na API (T-029, modo declarado), com até 4 envios simultâneos.

**Correção:** antes de abrir com `ZipFile`, ler o registro de fim de diretório (EOCD, e o localizador ZIP64) nos últimos ~64 KiB. Recusar com `pacote_excede_limites` se o total de entradas passar de `max_entradas` ou se o tamanho do diretório central (`size_cd`) passar de `max_entradas × (46 + teto de nome/extra)`. Conferir o `size_cd` importa porque o `zipfile` percorre `size_cd`, e não o contador de entradas, que pode ser forjado.

### S4 — Baixo: nome longo causa ENAMETOOLONG e 8 tentativas (mesma causa do A1)
**Onde:** `jobs.py:122-123` e `jobs.py:95-96`.

O nome pode ter 255 **caracteres**, mas o limite do sistema de arquivos é 255 **bytes**. Um nome com caracteres não ASCII estoura esse limite, o `OSError` é tratado como `storage` transitório, o pedido ocupa a vaga ativa por cerca de 35 minutos, a descompressão real se repete 8 vezes e o motivo final é falso (`indisponibilidade_temporaria`).

**Correção:** usar um nome temporário fixo (por exemplo `documento` + extensão detectada) ou cortar o stem por bytes. Tratar `ENAMETOOLONG` e `EINVAL` como erro definitivo.

### S5 — Baixo: cópias do documento sobram em /tmp depois de queda
**Onde:** `jobs.py:120`, `tempfile.TemporaryDirectory(prefix='training-ingest-')` no TMP do sistema.

Num SIGKILL ou queda por falta de memória (provocável por S1), o `finally` não roda. O arquivo do usuário fica em disco sem prazo, e nada limpa `training-ingest-*` na partida do worker. Isso contraria o objetivo do DOC-ARM-001 e acumula uso de disco.

**Correção:** usar um diretório privado do worker (`WORKER_TMPDIR`, modo 0700) esvaziado na partida, de preferência em tmpfs, com `RLIMIT_FSIZE`.

Observação no mesmo tema: no Postgres, o `DELETE` é uma remoção lógica. Os bytes continuam em tuplas mortas e TOAST até o VACUUM, e no WAL e nos backups. Convém registrar isso como retenção residual.

### S6 — Baixo: o fencing não distingue uma execução zumbi do job retomado
**Onde:**
- `reconciliation.py:16-21`: o `retry_job` mantém o mesmo `job.id`.
- `packages/lineage/src/training_lineage/documentos.py`: `claim` (`:96-106`), `touch` e `finish` cercam só por `job_id`.

Se o worker perde o heartbeat mas continua vivo, a execução antiga e a retomada passam as duas pelo fencing, e o término da execução obsoleta pode prevalecer. A reserva da ingestão impede publicação dupla, então o impacto se limita a trabalho repetido e a qual estado final fica gravado.

**Correção:** gravar `context.job.attempts` no `claim` e cercar `touch` e `finish` pelo par `(job_id, attempt)`.

### S7 — Informativo: possíveis vazamentos em log
1. Erros de banco fora do `try` (`claim`, `touch` e `finish` em `jobs.py:111-112,142-149`, e a reconciliação) chegam ao log da Procrastinate com a mensagem do servidor. Numa violação de CHECK, o Postgres inclui `DETAIL: Failing row contains (...)` com `owner_id` e `filename`, e o `hide_parameters` não cobre o DETAIL. Hoje isso só acontece com bug; não há conteúdo do documento envolvido.
2. `PedidoEmProcesso.content` (`documentos.py:34-41`) aparece no `repr` do dataclass. Qualquer log futuro do objeto ou ferramenta que capture variáveis locais copiaria até 20 MiB do documento. Correção: `field(repr=False)`.

### S8 — Informativo: privilégios do usuário do banco
O SQL vendorizado não tem `SECURITY DEFINER` e todas as funções rodam com os direitos de quem chama, então não há escalada de privilégio. Porém o mesmo papel migra e executa API e worker. Esse papel é dono das tabelas e pode desligar os gatilhos com `ALTER TABLE ... DISABLE TRIGGER` e enfileirar qualquer tarefa registrada. Portanto as invariantes do DOC-ARM-001 protegem contra bug, não contra comprometimento. Isso já existia no projeto antes desta mudança; sugiro separar o papel de migração do papel de execução numa mudança própria.

## O que foi conferido e está correto
- **Isolamento por dono:**
  - `get`, `list` e `check_limits` filtram por `owner_id` no SQL; `motivo_sem_trechos` filtra por dono e versão.
  - O gatilho recusa versão de outro dono (`0008_document_request.py`, bloco `versão fora do dono`).
  - O job só recebe `request_id` (`fila.py:39`) e usa o `owner_id` gravado no pedido.
  - `claim`, `touch` e `finish` sem filtro de dono são aceitáveis porque só o worker, que é confiável, os chama.
- **Bytes apagados:**
  - Todo término passa por `finish` (`jobs.py:106-110,147-149`; `documentos.py` na reconciliação), que apaga o conteúdo na mesma transação.
  - O gatilho adiado impede pedido terminal com bytes e pedido ativo sem bytes íntegros (conferindo sha256 e tamanho).
  - `TRUNCATE` e `DELETE` do pedido são recusados.
- **Reconciliação limitada:** `requeues` vai de 0 a 3 por CHECK e o gatilho exige `requeues+1`. Há limite de `attempts ≥ 8`, `LIMIT 100` e `SKIP LOCKED`. O `AlreadyEnqueued` roda em savepoint, e um `retry_job` de job `doing` em conflito o encerra como `failed` (SQL `:414-433`). Não encontrei caminho de trabalho infinito; o pior caso fica em 32 execuções por pedido.
- **ZIP e XML:**
  - Entradas cifradas e compressão diferente de stored/deflate são recusadas.
  - Os tamanhos declarados e a razão de compressão são checados.
  - A descompressão real é feita em blocos de 64 KiB contando os bytes de verdade.
  - CRC inválido ou tamanho forjado viram `arquivo_invalido`.
  - Nada é extraído para disco e os nomes internos nunca viram caminho.
  - python-docx e o backend msword da Docling usam `resolve_entities=False`, e a Docling limita imagens a cerca de 89,5 milhões de pixels.
- **Markdown:** UTF-8 estrito e sem controles. Na Docling, `enable_remote_fetch` e `enable_local_fetch` são `False` por padrão, então não há SSRF nem leitura de arquivo local via `![](...)`.
- **Nome de arquivo:** fica só o último componente, em NFC, sem caracteres Cc/Cf/Cs/Co/Zl/Zp (quebra de linha e controles bidi), e sem pontos e espaços no início. Há CHECK no banco. O arquivo temporário fica num diretório 0700, aberto com `O_EXCL|O_NOFOLLOW` e modo 0600.
- **Logs e segredos:**
  - O worker registra só categoria e tipo da exceção.
  - `IngestaoTransitoria` é levantada fora do `except`, sem a cadeia de exceções do fornecedor.
  - A Docling é encapsulada com `from None`.
  - O engine próprio usa `hide_parameters=True`.
  - A CLI dá mensagem genérica, `database_url` tem `repr=False` e a Procrastinate recebe kwargs sem a URL.
- **Injeção indireta:** o worker usa o `ingest_document` completo, com triagem e juiz, e o título e o contexto entram no texto avaliado (`protocol.py` `_assess*`). `pronto` só sai com trechos autorizados, e o bloqueio total vira `recusado/injecao_detectada`. Não existe opção que pule a verificação.
- **Migrações:** a `0007` confere o sha256 do SQL antes de executar, e o downgrade usa lista fechada de objetos. Na `protocol.py`, exceção desconhecida passa a `internal` sem nova tentativa; `OSError` continua transitório (ressalva A2 da revisão funcional).

## Arquivos revisados
- `apps/worker/src/training_worker/{__init__,app,cli,config,jobs,reconciliation}.py`
- `packages/lineage/src/training_lineage/{documentos,fila,tables,config}.py`
- `migrations/versions/0007_procrastinate.py` e `0008_document_request.py`
- `migrations/sql/procrastinate-3.12.0-schema.sql`: cabeçalho, `fetch_job_v2`, `retry_job_v2`, notify, e busca por `SECURITY DEFINER`, `GRANT` e `search_path`
- `packages/contracts/src/training_contracts/documentos.py`
- `packages/ingestion/src/training_ingestion/protocol.py`: classes de erro e `_failure_category`
- `core.py` (`DoclingParser`) e `__init__.py`
- Defaults conferidos em `.venv`: Docling (`pipeline_options`, backends md/html/msword, `backend_options`), python-docx (`parser`) e Procrastinate (`worker.py`, `queries.sql`)
- Delta, design e a revisão funcional anterior da T-028

Não vi o diff do git de `protocol.py` porque não tenho shell; avaliei o estado atual do arquivo.