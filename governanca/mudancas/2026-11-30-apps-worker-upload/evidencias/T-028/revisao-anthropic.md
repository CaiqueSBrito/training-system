# Revisão independente (Anthropic) — T-028 (`2026-11-30-apps-worker-upload`)

- **Tarefa**: T-028 — criar a `apps/worker` com a fila e o job de ingestão
- **Requisitos**: DOC-ARM-001, DOC-ENV-003, WRK-JOB-001, WRK-ING-001, WRK-REC-001
- **Autor**: `openai` (`rag-backend`, dispatch `ctx_cd12037ce612` e seguintes, fechamento `ctx_12510399fc37`)
- **Revisor**: `anthropic` (Claude Code, Opus 5.5; task `task_8f3d60d39920`, dispatch `ctx_de968e3b73f2`)
- **Commit revisado**: `755077b` (inclui `ee0cb1b`, `f17a7b7`, `7253bca`)
- **Modo**: somente leitura; único arquivo escrito é este (efeito colateral do pytest restaurado, ver A6). Sem commit.

## Veredito

**Ajustes necessários** — um achado bloqueante pequeno (A1). O resto está conforme: enfileiramento na mesma transação, fencing, bytes apagados em todo término, reconciliação limitada sem duplicar, migrações aditivas com downgrade que recusa perda de dados, classificação explícita sem default transitório para exceção desconhecida, testes antigos alterados sem afrouxar asserção, sem mock em produto. Corrigido A1 (com caso novo), o veredito passa a **aprovado**. A revisão de segurança (`security-reviewer`) continua obrigatória e não está coberta aqui.

## Execução nesta revisão (uma vez)

```
uv run pytest -q -p no:cacheprovider apps/worker/tests \
  packages/lineage/tests/test_worker_migrations_t028.py \
  packages/ingestion/tests/test_classificacao_falhas.py \
  packages/contracts/tests/test_ingestao_error_code.py \
  packages/lineage/tests/test_auth_migration.py
123 passed in 37.11s
```

Status: **Passou** (Postgres e Qdrant locais do `infra`, saudáveis). Hashes dos 4 arquivos congelados conferem com `casos_aprovados` de `T-028.md:12-16` (inclusive o novo `ed2019c2…` de `test_worker_migrations_t028.py`).

Reprodução de A1, fora do repositório (diretório temporário da sessão):
`os.open(<tmp>/('a'*255 stem)+'.md', O_CREAT|O_EXCL|O_NOFOLLOW)` → `OSError errno 36` (ENAMETOOLONG); o mesmo com `'ç'*200` (400 bytes UTF-8). Status: **Passou** (o defeito se reproduz).

## Achados

### A1 — Bloqueante (médio): nome de arquivo longo vira falha “transitória” e repete 8 vezes

- `apps/worker/src/training_worker/jobs.py:122-123` monta o caminho temporário com `Path(pedido.filename).stem + detected.extensao`.
- O nome aceito pelo contrato e pelo banco tem até 255 **caracteres** (`packages/contracts/src/training_contracts/documentos.py:25,95-110`; CHECK `document_request_filename` em `0008_document_request.py:26`), mas o limite do sistema de arquivos é 255 **bytes**. Um nome com 255 caracteres ASCII sem extensão “útil”, ou ~130+ caracteres não ASCII, estoura `NAME_MAX`.
- `os.open` lança `OSError(ENAMETOOLONG)` → `classificar_falha` cai em `jobs.py:95-96` → `storage`, transitório → `IngestaoTransitoria` (`jobs.py:141-144`) → 7 novas tentativas com backoff (~35 min, `jobs.py:34-35`) mantendo os bytes, e o pedido termina `falhou/indisponibilidade_temporaria`.
- Consequência: viola “tentativas só para transitório” e informa ao usuário um motivo falso (indisponibilidade) para uma falha determinística causada pela entrada. Alcançável pela `POST /documents` da T-029 com um nome legítimo.
- Correção sugerida (dono: rag-backend): não derivar o nome do arquivo temporário do nome do usuário (ex.: nome fixo `documento` + extensão detectada; se a ingestão usa o nome do caminho como título/fonte, truncar o stem por **bytes** preservando a extensão). Caso novo: pedido com nome de 255 caracteres termina `pronto` (ou recusa definitiva), nunca `IngestaoTransitoria`.

### A2 — Não bloqueante: `OSError` inteiro classificado como transitório

- `packages/ingestion/src/training_ingestion/protocol.py:494-496` e `apps/worker/src/training_worker/jobs.py:95-96` tratam toda subclasse de `OSError` como `storage`/transitório, incluindo `FileNotFoundError`, `IsADirectoryError`, `NotADirectoryError`, `ENAMETOOLONG`, `EINVAL`.
- Está registrado e aprovado na tabela de `evidencias/T-028/classificacao-erros.md` (linha “OSError e subclasses conhecidas…”), por isso não bloqueia. Mas A1 mostra o custo: falhas determinísticas de E/S ganham tentativas. Sugestão para mudança futura: transitório só para `ConnectionError`, `TimeoutError` e errnos como `EIO`, `ENOSPC`, `EAGAIN`, `EMFILE`; demais `OSError` → `internal` definitivo.

### A3 — Nit: tabela `_CATEGORIAS` contradiz o tratamento de `IngestionBusy`/`IngestionLeaseLost`

- `jobs.py:48-52` declara `conflict` e `stale_generation` como não repetíveis, mas `jobs.py:81-84` os trata como repetíveis quando vêm de `IngestionBusy`/`IngestionLeaseLost`. É o comportamento documentado em `classificacao-erros.md` e coberto em `test_worker_classificacao.py:10-11`, e é correto (concorrência/fencing são transitórios). Só o comentário de `jobs.py:47` sugere que a tabela é a fonte única; recomenda-se dizer que ela vale apenas para `IngestionStageError`.

### A4 — Nit: referências de evidência na tarefa

- `tarefas/T-028.md:21`: WRK-ING-001 com `metodo: pytest` mas `ref` é a prova real (`real-r3/manifest.json`); o método deveria ser prova real, ou a ref apontar também `test_worker_documentos.py:153`.
- `tarefas/T-028.md:20`: WRK-JOB-001 aponta só a focal de migrações; os cenários de durabilidade e tentativas (`test_worker_documentos.py:135,177,191,208,222`) estão em `pytest.txt`.
- `tarefas/T-028.md:19,22,23`: DOC-ARM-001, WRK-REC-001 e DOC-ENV-003 apontam `pytest.txt`, cuja suíte é **Falhou** no total (10 falhas, nenhuma desses requisitos). Está honesto em `relatorio-r3.txt`, mas convém citar também esta revisão (123 passed sobre `755077b`), já que `0007` mudou depois da suíte (`alteracoes-apos-suite.json`).

### A5 — Observação: downgrade da 0007 descarta histórico da fila

- `0007_procrastinate.py:29-53` recusa downgrade só com jobs `todo`/`doing`; jobs `succeeded`/`failed` e `procrastinate_events` são apagados. Aceitável porque a 0008 só desce sem nenhum `document_request` (`0008_document_request.py:131-133`) e não há FK de negócio para a fila, mas o comportamento deveria constar no README da `apps/worker` ou no design.

### A6 — Não bloqueante: teste reescreve evidência versionada, e a versionada está defasada

- `apps/worker/tests/test_worker_chat_diagnostico.py:86` grava `evidencias/T-028/diagnostico-chat-offline.json` a cada execução de `pytest`. A rodada desta revisão sobrescreveu o arquivo; ele foi restaurado com `git checkout` para o conteúdo de `755077b`, e nenhuma outra evidência foi tocada.
- O diff dessa sobrescrita mostra que o JSON versionado foi gerado com um documento de **252 bytes**, mas o teste em `755077b` usa o documento de **1318 bytes** (o mesmo da real-r3). Ou seja, a evidência versionada não corresponde ao código do teste atual (status continua `Passou` nos dois).
- Sugestão: o teste grava só em `tmp_path`/diretório indicado por variável explícita, e a evidência é regenerada uma vez, de propósito, a partir do teste atual.

## Conferência por item do despacho

| Item | Resultado | Onde |
| --- | --- | --- |
| Job enfileirado na mesma transação | Conforme | `fila.py:32-39` usa `connection=` da Procrastinate com a conexão psycopg da transação SQLAlchemy aberta (recusa sem transação, `fila.py:33-34`); `test_worker_documentos.py:401` prova rollback conjunto; lock/queueing_lock por pedido (`fila.py:36-38`). |
| Tentativas só para transitório | Conforme, exceto A1 | `TentativasIngestao` só repete `IngestaoTransitoria` (`jobs.py:32-36`); só ela sai da função do job, sem cadeia do fornecedor (`jobs.py:139-144`); mesma condição `attempts+1 < 8` nos dois lados. |
| Classificação explícita, sem default transitório | Conforme (A2, A3 como ressalvas) | `protocol.py:494-496` → desconhecida vira `internal`, `retryable=False`; `jobs.py:74-80,86-90,97` → código/categoria desconhecida vira `internal` definitivo; `internal` nunca repete mesmo com flag. Casos `test_classificacao_falhas.py` e `test_worker_classificacao.py:9-42`. |
| `internal` persistido | Conforme | CHECKs estendidos na 0008 (`0008_document_request.py:109-120`) idênticos aos da 0003 mais `internal` (conferido contra `0003_canonical_audit_protocol.py:25,161`); `tables.py:124` igual; `test_worker_classificacao.py:48-57`. |
| Bytes apagados (DOC-ARM-001) | Conforme | `finish` apaga o conteúdo na mesma transação (`documentos.py:111-125`); todos os términos passam por `finish` (`jobs.py:105-109,147-149`, `documentos.py:148-150`); trigger diferido impede terminal com conteúdo e ativo sem conteúdo íntegro (`0008_document_request.py:83-98`); transitório mantém bytes (`test_worker_documentos.py:177`). |
| Reconciliação sem duplicar (WRK-REC-001) | Conforme | Só pedidos sem job `todo`/`doing`, `FOR UPDATE SKIP LOCKED`, limite 100 e 3 reenfileiramentos (`documentos.py:137-160`); `AlreadyEnqueued` em savepoint; trigger exige `requeues+1` e estado `pendente` ao trocar job (`0008_document_request.py:65-68`); stalled jobs reaproveitam o mesmo job (`reconciliation.py:14-21`); casos `test_worker_documentos.py:303-399`. |
| Versão reaproveitada (WRK-ING-001) | Conforme | Ingestão existente chamada com `owner_id` do pedido (`jobs.py:126-127`); `test_worker_documentos.py:153` (mesma versão, chunks e pontos); prova real-r3: `pronto`, 1 chunk/1 ponto, chat `ok` com 2 citações da versão ingerida. |
| Formato pelo conteúdo (DOC-ENV-003) | Conforme | `detectar_formato(..., verificar_descompressao=True)` com limites configuráveis e confronto com o formato gravado (`jobs.py:116-119`); `test_worker_documentos.py:241,416`. |
| Migrações aditivas, downgrade seguro | Conforme (A5) | 0007 aplica esquema fixado por sha256 (`0007_procrastinate.py:13-20`) e desce por lista fechada, sem CASCADE; 0008 só cria objetos e alarga CHECKs; downgrade recusa pedidos e `internal` persistido antes de qualquer DROP (`0008_document_request.py:129-141`). Nenhuma migração anterior tocada. |
| Testes antigos alterados sem afrouxar | Conforme | `test_auth_migration.py`: só a cabeça 0006→0008, preservação no downgrade intacta. `test_chat.py:209`, `test_lineage.py:270`, `test_ressalvas_persistencia.py:272`: `compare_metadata` ignora só tabelas `procrastinate_*` (autorizado); `test_lineage.py:213-215` ampliou o conjunto exato de tabelas. `test_indexing.py:195`: `storage`→`internal` é a expectativa correta para `RuntimeError` pela decisão humana; asserções de ilegibilidade do ponto sem ack mantidas. `test_worker_migrations_t028.py:35`: só `sorted(...)` nos nomes de tabela, decisão registrada; linhas comparadas exatamente. |
| Sem mock em produto | Conforme | Nenhum mock/stub/fake em `apps/worker/src`, `documentos.py`, `fila.py`, `protocol.py`. Dublês só em `apps/worker/tests` (substituição de `GeminiModels` por `T028_MODEL_FAILURE`). `run_worker_real.py` usa modelos, Postgres e Qdrant reais. |

## Fora do escopo desta revisão

Revisão de segurança `seguranca-llm` (obrigatória pela tarefa), C13 pré-existente e juiz real com HTTP 503 da suíte original (registrados como Falhou na evidência do autor), rota `POST /documents` (T-029) e gate G4.
