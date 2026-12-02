# Revisão `google` do `design.md` (mudança `2026-11-30-apps-worker-upload`) — T-028

Revisor: `google` (worker Orca `task_aab60cac4687`, dispatch `ctx_3bfce3ec6555`) | Data: 2026-12-02  
Commit revisado: `6aa0296` (`governanca/mudancas/2026-11-30-apps-worker-upload/design.md`, autor arquiteto fallback `openai`).  
Fontes conferidas: `apps/worker/src/training_worker/{isolation,jobs,config}.py`, `packages/lineage/src/training_lineage/documentos.py`, `packages/llm/src/training_llm/retry.py`, `evidencias/T-028/{relatorio-r7,relatorio-r8,relatorio-r9,classificacao-erros}.md`.  
Escopo: revisão estática somente leitura (sem testes, sem commit e sem editar outros arquivos).

## Veredito

**Aprovado.** Todas as alterações do commit `6aa0296` em `design.md` refletem com fidelidade o código atual e os relatórios R7, R8, R9 e `classificacao-erros.md`, sem descrever comportamento inexistente nem conceder aceite indevido.

## Conferência ponto a ponto

| Critério | Evidência (`design.md` × código / relatórios) | Status |
| --- | --- | --- |
| **Processo filho e limites** | `design.md:126,129,131,262,267` descreve corretamente nome temporário fixo `documento<extensao>` (`jobs.py:148`), execução integral de `Ingestor.ingest` em filho `spawn` (`isolation.py:101,162-186`), `RLIMIT_DATA=4 GiB`, `RLIMIT_AS=16 GiB`, `RLIMIT_CPU=300 s`, `RLIMIT_FSIZE=20 MiB`, `wall_seconds=600 s`, IPC JSON limitado a `16 KiB` (`isolation.py:62-65,121-130`) e as limitações reais (sem sandbox de rede/credenciais nem teto agregado do host; `relatorio-r7.md:46`). | Conforme |
| **Ordem `CPU < prazo < lease`** | `design.md:130` descreve exatamente `cpu_seconds < wall_seconds < LEASE_SECONDS` (`900 s`), recusa de igualdade/inversão no construtor e no ambiente/arquivo, defaults `300 < 600 < 900` e timeout separado da Docling (`300 s`, `1000` páginas, `20 MiB`), coincidindo com `config.py:10,23-37` e `relatorio-r8.md:7-9` / `relatorio-r9.md:10`. | Conforme |
| **Classificação da Alternativa A** | `design.md:133-155,231` alinha `WallTimeExceeded` (`timeout` transitório, classificado antes de `ResourceRejected`, mantendo bytes e terminando em `falhou/indisponibilidade_temporaria` ao esgotar), `ResourceRejected` (`internal` definitivo, `falhou/erro_interno`), restrição de `recusado/arquivo_invalido` a evidência de conteúdo/parse e a limitação adjacente da Docling (`falha_no_parse`/`PARTIAL_SUCCESS`), coincidindo com `isolation.py:14-19,122-139`, `jobs.py:76-99` e `classificacao-erros.md:58-60,96-107`. | Conforme |
| **Fencing por `(job_id, attempt)`** | `design.md:51,81,123-128,186,319-322` documenta coluna `attempt`, `claim` prévio no passo 1 (`jobs.py:127-135`), validação de `attempt` em `claim`/`touch`/`finish` (`documentos.py:94-125`), retorno sem retry se `touch` retornar `False` (`jobs.py:169-172`) e reset `attempt=0` na reconciliação (`documentos.py:157-158`). | Conforme |
| **Repetição de transporte da T-039** | `design.md:166` confere integralmente com `packages/llm/src/training_llm/retry.py:10,17-49,125-156`: padrão 3 tentativas (1–10), atraso inicial 1 s, teto 8 s, jitter 1 s, HTTP `408/429/500/502/503/504` + conexão/timeout (sem repetir 400/402/403), retry nativo no Gemini/embedding e laço próprio nos juízes LiteLLM, variáveis `LLM_RETRY_*`, `attempts=1` desliga repetição, permanência dentro do prazo integral do filho sem renovar lease nem alterar o histórico da falha Gemini 503 de `relatorio-r9.md:15,24`. | Conforme |

## Achados

Nenhum achado bloqueante.

- **Notas menores pré-existentes (fora do diff de `6aa0296`, não bloqueantes):**
  1. `design.md:329` (§12) lista apenas `WORKER_CONCURRENCY` e `WORKER_DOCX_*` na linha de resumo de `apps/worker`, enquanto `config.py:58-68` também lê `WORKER_MEMORY_BYTES`, `WORKER_ADDRESS_SPACE_BYTES`, `WORKER_CPU_SECONDS`, `WORKER_FILE_BYTES`, `WORKER_WALL_SECONDS`, `WORKER_DOCUMENT_TIMEOUT`, `WORKER_MAX_NUM_PAGES`, `WORKER_MAX_FILE_SIZE` e `WORKER_TMPDIR` (os valores padrão dos limites já estão descritos em §5, linhas 129–130).
  2. `design.md:151` (tabela resumida) cita `OperationalError`/`TimeoutError` sem mencionar `ConnectionError` e os cinco `errno` de recurso (`jobs.py:105-108`), mas `design.md:133` já remete à tabela completa em `evidencias/T-028/classificacao-erros.md:56`.
