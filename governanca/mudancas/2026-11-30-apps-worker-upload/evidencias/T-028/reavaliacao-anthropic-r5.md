# Reavaliação independente (Anthropic) — T-028 R5

- **Commit reavaliado**: `8c4517e` (autor `openai`, `rag-backend`)
- **Revisor**: `anthropic` (Claude Code, Opus 5.5; task `task_51f9d183dfa6`, dispatch `ctx_7137987e1a90`)
- **Base**: `reavaliacao-anthropic-r4.md` (R4-1 a R4-5), `relatorio-r5.txt`, `calibracao-memoria-r5.json`, `pytest-r5.txt`
- **Modo**: somente leitura. Este arquivo é o único escrito. Sem commit.

## Veredito

**Aprovado com ressalvas.** Os dois bloqueantes da R4 foram corrigidos de fato e sobrevivem à execução focal desta reavaliação. As ressalvas abaixo não bloqueiam a T-028, mas pedem decisão ou registro do coordenador.

## Execução nesta reavaliação (uma vez)

```
GEMINI_API_KEY= OPENROUTER_API_KEY= HF_HUB_OFFLINE=1 uv run pytest -q -p no:cacheprovider -rs \
  apps/worker/tests packages/contracts/tests/test_documentos.py \
  packages/contracts/tests/test_documentos_zip_eocd.py packages/contracts/tests/test_documentos_xml_r5.py \
  packages/ingestion/tests/test_classificacao_falhas.py packages/ingestion/tests/test_docling_limits_r4.py
297 passed in 200.21s
```

- **Status: Passou.** Mesmo comando de `pytest-r5.txt`, mais `-rs`. Não houve skip. Postgres e Qdrant locais saudáveis, sem chamada a provedor de modelo.
- **Casos congelados: Passou.** sha256 de `conftest.py` (`76e95dfe…`), `test_worker_config.py` (`7893e1ed…`), `test_worker_documentos.py` (`8d1a1f0c…`) e `test_worker_migrations_t028.py` (`ed2019c2…`) conferem com `casos_aprovados`.
- Durante a execução, outros agentes alteraram arquivos fora destes testes (`apps/web`, `infra`, evidências de T-030/T-031/T-034/T-037 e `apps/worker/Dockerfile`). Nada disso veio desta reavaliação.

Sondagem adicional, fora do repositório: `QdrantClient(url='http://127.0.0.1:1').collection_exists(...)` levanta `qdrant_client.http.exceptions.ResponseHandlingException`, e `DurableIngestionProtocol._failure_category` a classifica como `('internal', None, False)`. Status: **Passou** (comportamento confirmado; ver R5-1).

## Achados da R4

| Achado | Resultado | Evidência |
| --- | --- | --- |
| **R4-1** — 4 GiB de `RLIMIT_AS` recusava todo PDF | **Corrigido** | `isolation.py`: `RLIMIT_DATA` = `WORKER_MEMORY_BYTES` (4 GiB) e `RLIMIT_AS` = `WORKER_ADDRESS_SPACE_BYTES` (16 GiB). Calibração por parse real das fixtures: o PDF tem `VmPeak` 13,1 GiB e `VmData` 2,6 GiB; o DOCX, `VmPeak` 3,7 GiB. `test_R5_real_formats_reach_ready_in_default_child[pdf|docx]` leva `study.pdf` e `study.docx` pelo filho com os limites padrão até `pronto`, reserva `ready`, ack e pontos; passou aqui. `RLIMIT_DATA` (Linux ≥ 4.7) conta heap e mmap anônimo privado, que é onde o torch e a Docling alocam, então continua sendo um teto de memória útil. |
| **R4-2** — filho apagava a classificação transitória | **Corrigido para a tabela aprovada** (ver R5-1) | `isolation.py`: o ramo final usa `DurableIngestionProtocol._failure_category`, e só categoria e flag cruzam o IPC. `test_R5_child_preserves_raw_error_table` passa as dez classes e errnos pelo spawn real, sem a mensagem privada. `test_R5_failure_before_protocol_requests_retry_not_internal` prova que um `ConnectionError` antes do protocolo gera `IngestaoTransitoria`, com o pedido `processando` e os bytes mantidos. |
| **R4-3** — prazo e CPU cobrem a ingestão inteira | **Aberto, declarado** | O `relatorio-r5.txt` não o apresenta como resolvido. Continua pedindo decisão registrada em `design.md`. |
| **R4-4** — conteúdo de outra tarefa no commit | **Repetido** (R5-3) | — |
| **R4-5** — observações | Sem mudança | — |

## Achados de segurança da R4 (N2, N3)

- **N3 — Conforme.** Em `jobs.py`, um `touch` ou `finish` que retorna `False` agora encerra sem `IngestaoTransitoria`, inclusive no ramo esgotado. `test_R5_fenced_execution_returns_without_retry` cria a tentativa 1 do mesmo job em Postgres real durante a fase externa. Nos casos `transient` e `finish`, a execução antiga sai sem retry e a nova mantém `processando`, `attempt` e o conteúdo.
  - **Nit:** o caso `exhausted` grava `attempt=9` antes da execução, então o cercamento ocorre já no `claim`. O novo `if not finish: return` do ramo esgotado não é exercitado. A mudança é trivial e está correta.
- **N2 — Conforme no mérito.** Em `documentos.py`, todo membro que não é candidato a mídia (`word/media/...` com extensão de mídia conhecida, sem `..`, sem barra invertida) conta no teto de XML. O próprio `[Content_Types].xml` entra nesse teto antes de ser lido. O manifesto é lido incrementalmente com Expat, com DTD e entidades proibidas e entidade externa recusada. Mídia declarada XML volta a contar. Manifesto inválido fecha a exceção de mídia. Os casos de `test_documentos_xml_r5.py` e as regressões de contrato passaram aqui.
  - **Ressalva de governança:** veja R5-2.

## Ressalvas novas

### R5-1 — Não bloqueante (requer decisão): falha de transporte do Qdrant continua `internal` definitivo

A exceção do cliente Qdrant (`ResponseHandlingException`, sobre `httpx`) não é `ConnectionError` nem `OSError`. Por isso cai em `internal`/`False`, tanto no `ensure_collection` do filho quanto em `upsert` dentro do protocolo.

Isso é coerente com a tabela aprovada (exceção não reconhecida vira `internal`) e já acontecia desde a R3, então não é regressão. Mas uma oscilação do Qdrant encerra o pedido como `falhou/erro_interno`.

**Sugestão:** acrescentar a família de transporte do Qdrant e do `httpx` à tabela (`storage`/transitório), com caso próprio, nesta tarefa ou numa mudança seguinte.

### R5-2 — Governança: `packages/contracts` editado pelo `rag-backend`

`T-028.md:34` proíbe editar `packages/contracts` "salvo pedido ao arquiteto". O dono é o papel `arquiteto`. A decisão registrada (`T-028.md:66`) despacha N2 ao dispatch do `rag-backend`, sem dizer que o escopo foi ampliado para contracts.

**Ação do coordenador:** registrar a autorização ou a revisão do arquiteto sobre `_xml_em_midia` e `_candidata_midia`. O mérito técnico foi conferido acima.

### R5-3 — Nit: arquivos de outras tarefas no commit `Refs: T-028`

`8c4517e` inclui `apps/worker/Dockerfile` e `.dockerignore`, que referenciam DEP-IMG-001 e ADR-0019 e são da mudança `2026-12-01-deploy-producao` (T-033). O commit também inclui `reavaliacao-anthropic-r4.md`. Isso mistura rastreabilidade, como no R4-4.

O Dockerfile traz imagens base `uv` e `python:3.13.11-slim`, pacotes apt e baixa os modelos da Docling no build. Essa aprovação pertence à T-033, não a esta revisão.

### R5-4 — Residual: calibração feita em fixtures de uma página

O `VmData` medido no PDF (2,6 GiB) deixa cerca de 1,4 GiB de margem sob 4 GiB, e foi medido num documento mínimo. O próprio relatório e o README reconhecem que a calibração vale para as fixtures e para esta máquina. Os limites são configuráveis, e o README pede limite de cgroup no deploy.

**Recomendação para o deploy:** medir um PDF próximo do máximo aceito (muitas páginas e imagens) com os limites padrão antes de fixar os valores de produção.

## Fora do escopo

R4-3 (decisão), N1, I1 e I2 (aceitos como residuais pelo coordenador), revisão `seguranca-llm` da R5 e gate G4.
