# T-027 — inspeção do design contra a tarefa e os requisitos

Autor: `arquiteto` (anthropic), 2026-12-01. Inspeção do próprio autor; a revisão independente é da google (T-027, campo Revisão). Não substitui G3 nem revisão.

## Itens pedidos pela tarefa

| Item pedido (T-027 / despacho) | Onde no `design.md` | Status |
| --- | --- | --- |
| Tabela do pedido: colunas, restrições, estados e transições (estado, dono, nome, `sha256`, bytes até o fim, motivo, versão resultante) | §2 (duas tabelas, gatilho de transição, gatilho adiado, tabela de transições) | Passou (inspeção) |
| Enfileiramento na mesma transação do pedido, com psycopg e a conexão SQLAlchemy da linhagem | §3 (`connection=conn.connection.driver_connection`; conector nunca aberto; confirmado no código 3.12.0) | Passou (inspeção) |
| Nome e argumentos do job | §5 (`training.documentos.ingerir_pedido`, `{"request_id"}`, `lock`/`queueing_lock`) | Passou (inspeção) |
| Tentativas e classificação transitório/definitivo | §5 (tabela de classificação), §6 (8 execuções, espera 30–600 s, cobre lease de 900 s) | Passou (inspeção) |
| Momento de apagar os bytes | §2 (gatilho adiado), §5 passo 5 (`finish` na mesma transação do estado terminal), §7 (reconciliação esgotada) | Passou (inspeção) |
| Reconciliação de pedido sem job | §7 (job travado por heartbeat; pedido sem job `todo`/`doing` pela PK; savepoint contra `AlreadyEnqueued`; limite de 3) | Passou (inspeção) |
| Esquema da Procrastinate × Alembic: quem aplica, ordem | §8 (`0007` com `schema.sql` 3.12.0 copiado e conferido por sha256, `0008` do pedido; só `migrate()`; teste de igualdade com o pacote instalado) | Passou (inspeção) |
| Pools da API e do worker | §9 (tabela, orçamento 35 conexões por instância) | Passou (inspeção) |
| Motivos categóricos expostos | §10 (pedido e envio), contrato `MotivoPedido`/`MotivoRecusaEnvio` | Passou (inspeção) |
| Limites de descompressão do DOCX e formato pelo conteúdo | §11 (regras 1–6; modo declarado na API, real no worker) | Passou (inspeção) |
| Interface pública exata para T-028 e T-029 | §12 | Passou (inspeção) |
| Alternativas descartadas | "Alternativas consideradas" (15 linhas) | Passou (inspeção) |
| Contrato compartilhado em `packages/contracts`, testes antes, arquivo novo, parar no G3 | "Contratos afetados"; `packages/contracts/tests/test_documentos.py`; `g3-casos.txt`, `g3-falhando.txt` | Passou (casos escritos e falhando pelo motivo certo); implementação **Não executado** (aguarda G3) |

## Requisitos da tarefa (frontmatter: DOC-ENV-001, DOC-ARM-001, WRK-JOB-001, WRK-REC-001)

| Requisito / cenário | Como o design cumpre | Status |
| --- | --- | --- |
| DOC-ENV-001: 202 com id; pedido pendente do dono da sessão e job que o referencia | §3: `create` + `enqueue_ingestion` na mesma transação; `job_id` no pedido e `request_id` no `args` do job; resposta `DocumentoPedido` | Passou (inspeção) |
| DOC-ENV-001: sem CSRF/sessão → 403/401, nada criado | §4: dependências antes de ler o corpo; transação só depois | Passou (inspeção) |
| DOC-ENV-001: falha ao enfileirar → nem pedido nem bytes | §3: exceção do `INSERT` do job aborta a mesma transação | Passou (inspeção) |
| DOC-ARM-001: concluída → bytes não existem e `sha256` continua | §2: `content` em tabela separada; gatilho adiado "terminal ⇒ sem conteúdo"; `sha256` em `document_request`, imutável | Passou (inspeção) |
| DOC-ARM-001: transitória com nova tentativa → bytes continuam | §5 passo 6 (`touch`, sem apagar); gatilho adiado "não terminal ⇒ exatamente um conteúdo" | Passou (inspeção) |
| WRK-JOB-001: job sobrevive a reinício do worker | §5/§8: job em `procrastinate_jobs` no Postgres; §7.1 retoma job `doing` de worker morto | Passou (inspeção) |
| WRK-JOB-001: transitório repetido até o limite; esgotado → `falhou` categórico | §6 (8 execuções); §5 última tentativa → `falhou`/`indisponibilidade_temporaria` | Passou (inspeção) |
| WRK-REC-001: job removido → novo job e pedido processado | §7.2: `job_id` sem linha `todo`/`doing` → `enqueue_ingestion` + novo `job_id` | Passou (inspeção) |
| WRK-REC-001: pedido com job ativo → nenhum job novo | §7.2: `NOT EXISTS` pela PK + `queueing_lock` + savepoint | Passou (inspeção) |

## Requisitos de T-028/T-029 que dependem do design (conferência de suficiência da interface)

| Requisito | Peça do design | Status |
| --- | --- | --- |
| DOC-ENV-002 (413 antes da leitura, inclusive chunked) | §4 (ordem na rota, `Content-Length`, leitura limitada de `request.stream()`) | Passou (inspeção) |
| DOC-ENV-003 (415 pelo conteúdo; bomba de zip → recusado) | §11, `detectar_formato`; casos `test_executavel_ou_binario_renomeado`, `test_bomba_por_razao_declarada`, `test_tamanho_declarado_forjado_so_e_pego_na_descompressao_real` | Passou (inspeção); casos **Não executado** com sucesso (aguardam G3 e implementação) |
| DOC-LIM-001 (10/h, 2 ativos, 429 sem gravar) | §3 (trava consultiva por dono, contagem na própria tabela) | Passou (inspeção) |
| DOC-EST-001 (só do dono, mesmo 404, motivo categórico) | §12 `get`/`list` filtram por dono no SQL; `DocumentoPedido` sem trecho nem traceback; caso `test_recusa_envio_so_aceita_motivo_categorico` | Passou (inspeção) |
| WRK-ING-001 (ingestão existente, `owner_id` do pedido, reuso de versão) | §5 passo 4 (`ingest_document` com `owner_id` do pedido; reuso pelo protocolo existente); `packages/ingestion` não muda | Passou (inspeção) |

## Restrições da tarefa

| Restrição | Verificação | Status |
| --- | --- | --- |
| Não editar `apps/`, outros pacotes, ADRs, frontmatter da tarefa | `git status --short` mostra só `design.md`, `evidencias/T-027/` e `packages/contracts/tests/test_documentos.py` | Passou |
| Não instalar dependência | nada instalado; o wheel da Procrastinate foi só baixado para leitura no diretório temporário da sessão, fora do repositório; `uv.lock`/`pyproject.toml` intactos | Passou |
| Não implementar contrato antes do G3 | `training_contracts/documentos.py` não existe; coleta falha com `ModuleNotFoundError` (`g3-falhando.txt`) | Passou |
| Casos existentes intactos | `contracts-existentes.txt`: 228 passaram sem o arquivo novo | Passou |
| Sem commit | nenhum commit feito | Passou |

## Pontos para o orquestrador / humano

1. **G3**: aprovar `packages/contracts/tests/test_documentos.py` (sha256 em `g3-casos.txt`). Enquanto não houver implementação, `uv run pytest packages/contracts` interrompe na coleta deste arquivo; a suíte antiga passa com `--ignore` (evidência acima).
2. **Dono da implementação de `training_contracts/documentos.py`**: o design a põe na T-027 (papel dono do pacote) depois do G3, antes da T-028.
3. **Escopo da T-028 em `packages/lineage`**: inclui `pyproject.toml` (dependência `procrastinate`), `fila.py`, `documentos.py` e `migrations/sql/`; confirmar ao despachar.
