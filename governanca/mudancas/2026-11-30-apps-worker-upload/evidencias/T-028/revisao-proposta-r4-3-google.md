# Revisão `google` da proposta R4-3 — T-028

Revisor: `google` (worker Orca `task_dacd661e81c6`, dispatch `ctx_0ae45bf1c3f7`) | Data: 2026-12-02  
Proposta revisada: `governanca/mudancas/2026-11-30-apps-worker-upload/evidencias/T-028/proposta-r4-3.md` (autor `openai`, papel arquiteto em fallback, dispatch `ctx_ad0f632d2c56`).  
Fontes conferidas: `governanca/mudancas/2026-11-30-apps-worker-upload/design.md`, `evidencias/T-028/classificacao-erros.md`, `packages/contracts/src/training_contracts/documentos.py`, `apps/worker/src/training_worker/{isolation,jobs,config,reconciliation}.py` e `packages/lineage/src/training_lineage/documentos.py`.  
Escopo: revisão estática somente leitura. Sem implementação, alteração de casos, aprovação de gate, testes, chamadas de rede/pagas ou commit.

## Veredito e recomendação

**Aprovada como proposta técnica** (sem achados bloqueantes; decisão semântica e gate de casos seguem pendentes).

**Recomendação:** adotar a **Alternativa A com a semântica mínima recomendada** (orçamento integral mantido no filho; prazo integral como `timeout` transitório na política vigente de 8 tentativas; exaustão de CPU/memória/FSIZE e morte indeterminada/IPC inválido como `falhou/erro_interno` definitivo; `recusado/arquivo_invalido` restrito a evidência de conteúdo conhecido). Caso o coordenador priorize evitar ocupação repetida da única vaga do worker (`WORKER_CONCURRENCY=1`) e custo de chamadas repetidas sobre recuperação automática de lentidão transitória, a variante com prazo definitivo (`falhou/erro_interno`) também é coerente e igualmente evita culpar o arquivo.

## Conferência contra design, contratos e código

| Critério | Análise (`arquivo:linha`) | Status |
| --- | --- | --- |
| **Manter limites integrais (Alternativa A vs B)** | `isolation.py:58-64,116,148-166` confirma que `run_bounded` supervisiona `Ingestor.ingest` inteiro com `RLIMIT_DATA=4 GiB`, `RLIMIT_AS=16 GiB`, `RLIMIT_CPU=300 s`, `RLIMIT_FSIZE=20 MiB` e `wall_seconds=600 s`, enquanto `design.md:251,256` descreve o filho como sendo do parse. Manter A preserva toda a contenção existente sem elevar tetos nem assumir a refatoração de transporte de `ParsedDocument` (incompatível com o IPC de 16 KiB em `isolation.py:123`) e recomposição de contenção pós-parse da Alternativa B. | Conforme |
| **Separar causas do supervisor** | Hoje `isolation.py:70-71,117-125,138` colapsa prazo excedido (`process.is_alive()`), `exitcode != 0`/pipe vazio, `MemoryError`/`_ResourceSignal` e payload inesperado em `ResourceRejected`, que `jobs.py:77-78` mapeia sempre para `recusado/arquivo_invalido`. A proposta separa corretamente prazo (`timeout` transitório), recurso (`falhou/erro_interno` definitivo) e morte indeterminada/IPC inválido (`falhou/erro_interno` definitivo), usando códigos fechados sem mensagem/traceback. | Conforme |
| **Não mascarar falha ambiental como `arquivo_invalido`** | Alinha o comportamento a `design.md:215,220` e `training_contracts/documentos.py:76-93` sem criar novos estados, motivos ou migrações: `recusado/arquivo_invalido` volta a depender de evidência de conteúdo (`FormatoRecusado(ARQUIVO_INVALIDO)` ou `IngestionError('falha_no_parse')`). A proposta também registra com honestidade (`proposta-r4-3.md:22`) a limitação adjacente de `DoclingParser.parse` ainda encapsular exceções amplamente como `falha_no_parse`, sem anunciar resolução universal. | Conforme |
| **Compatibilidade com contratos, CHECKs e persistência** | Não altera `EstadoPedido`, `MotivoPedido`, `MOTIVOS_RECUSADO`, `MOTIVOS_FALHOU` nem `document_request` (`design.md:45-46`). Preserva `touch`/`finish` cercados por `(job_id, attempt)` (`packages/lineage/src/training_lineage/documentos.py:106-125`), manutenção de bytes em falhas transitórias e remoção atômica de `document_request_content` em estados terminais. Alerta corretamente (`proposta-r4-3.md:52`) para não gravar códigos internos novos em colunas com `CHECK` restrito. | Conforme |

## Avaliação específica: lease 900 s × prazo 600 s e custo de retentativas

1. **Interação matemática lease 900 s × prazo 600 s × backoff (`jobs.py:24,37-41`, `design.md:9,155`):**
   - Ao matar o filho por `wall_seconds = 600 s` (`isolation.py:118`), o último `_renew()` dentro da ingestão pode ter ocorrido pouco antes dos 600 s, deixando a reserva `ingestion_reservation` ativa por **300 s a ~900 s** após o `SIGKILL`.
   - O backoff de `TentativasIngestao` (`min(30 * 2**attempts, 600)`) soma `30 + 60 + 120 + 240 + 480 = 930 s` (> 900 s) até a tentativa 5 (de 0..7), mais `600 + 600` até a tentativa 7 (`2130 s` acumulados ≈ 35,5 min).
   - **Consequência prática:** se a reserva ficar presa após um kill na tentativa 0, as tentativas 1–4 falham rapidamente com `IngestionBusy` (custo apenas de leitura no Postgres, sem parse nem LLM), a **tentativa 5** (em +930 s) já encontra a lease vencida e reexecuta com nova geração, e, se novamente morta em 600 s com lease cheia, a tentativa 6 encontra `IngestionBusy` (+600 s) e a **tentativa 7** (+1200 s) faz a última execução real.
   - Assim, no pior caso com reserva ativa no momento do kill, as 8 tentativas resultam em **2 a 3 execuções reais** (e não 8 execuções de 600 s), recuperando automaticamente sem violar o fencing nem forçar liberação da reserva.
   - Enquanto `process.join(600)` aguarda em thread, o loop assíncrono do worker pai segue enviando heartbeat a cada 10 s, evitando falso disparo de `get_stalled_jobs(seconds_since_heartbeat=120)` (`apps/worker/src/training_worker/reconciliation.py:14-15`).

2. **Custo e equidade de retentativas:**
   - Mesmo limitado a 2–3 execuções reais quando há lease residual (ou até 8 se o timeout ocorrer antes da reserva ou sem renovação recente), cada execução que atinge `wall_seconds=600 s` ocupa a única vaga de `WORKER_CONCURRENCY=1` por **10 minutos** e pode repetir chamadas de juiz/embedding antes de ser encerrada (no pior caso com reconciliação `requeues ≤ 3`, o teto teórico do design continua `(3 + 1) × 8`, embora a reconciliação só atue quando não há job ativo).
   - Esse custo é aceitável para o volume previsto (ADR-0012) e coerente com o tratamento já vigente de `TimeoutError`, desde que **apenas o prazo integral** seja transitório e que CPU/memória/FSIZE/morte indeterminada permaneçam definitivos — exatamente como a proposta desenha.

## Achados e notas técnicas (não bloqueantes)

Nenhum achado bloqueante. Notas para a implementação futura após decisão:

1. **`RLIMIT_CPU` com `soft == hard` em Linux (`isolation.py:60`):** `setrlimit(RLIMIT_CPU, (300, 300))` faz o kernel enviar `SIGKILL` ao atingir o limite rígido (ou imediatamente após `SIGXCPU`, frequentemente antes de o handler Python escrever no pipe), resultando em `exitcode == -9` indistinguível de OOM killer. Na proposta, tanto exaustão de recurso quanto morte sem diagnóstico convergem para `falhou/erro_interno` definitivo (`proposta-r4-3.md:45-46`), então o comportamento externo é consistente; apenas evitar, na implementação/logs, afirmar distinção confiável entre `SIGKILL` por OOM e `SIGKILL` por `RLIMIT_CPU` enquanto `soft == hard`.
2. **Alinhamento de `design.md` e `classificacao-erros.md`:** após decisão da coordenação entre a recomendação (prazo transitório) e sua variante (prazo definitivo), atualizar explicitamente `design.md:128-146,215,220,251,256` e `evidencias/T-028/classificacao-erros.md:58,95-98` para refletir que o filho cobre a ingestão inteira e registrar os novos ramos do supervisor.
3. **Casos congelados e gates:** manter inalterada a regra de que casos aprovados não podem ser alterados sem gate registrado e que a implementação só começa após decisão e despacho do papel `rag-backend`.
