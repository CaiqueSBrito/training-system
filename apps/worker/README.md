# Worker de documentos

Adaptador fino sobre `training_ingestion.ingest_document`, com fila Procrastinate
3.12.0 no Postgres da aplicação (ADR-0010/0012). O operador aplica as migrações
com `training_lineage.migrate(engine, 'head')` antes de iniciar o processo:

```sh
uv sync --all-packages
uv run training-worker
```

`training-worker --once` drena somente jobs vencidos e encerra; não espera as novas
agendas de retry. `--env-file` escolhe o arquivo de configuração (padrão `.env`).
O worker recusa revisões diferentes de 0008 e não migra automaticamente.

O envio usa `enqueue_ingestion(conn, request_id)` e
`DocumentRequestRepository(conn).create(...)` na mesma transação SQLAlchemy. A
fila recebe somente o UUID do pedido; dono, bytes e nome vêm do registro durável.
O repositório mantém SHA-256/estado e apaga os bytes na transação de encerramento.
O conteúdo temporário usa diretório 0700 e arquivo 0600; é removido ao terminar
cada execução. Não há troca de parser, chunker, guardrail, embedding ou índice.

Configuração, além de APP_POSTGRES_* e dos modelos já usados pela ingestão:

| Variável | Padrão | Uso |
| --- | --- | --- |
| WORKER_CONCURRENCY | 1 | Jobs simultâneos por processo |
| WORKER_DOCX_MAX_ENTRADAS | 1000 | Entradas no pacote zip |
| WORKER_DOCX_MAX_TOTAL_BYTES | 134217728 | Tamanho total descomprimido |
| WORKER_DOCX_MAX_RAZAO | 100 | Razão máxima para membro maior que 1 MiB |

Todas devem ser inteiros positivos. Pool da fila: mínimo 1, máximo concorrência+2,
mais uma conexão LISTEN; pool da linhagem: concorrência+1, sem overflow, espera
máxima de 10 s. Com o filho de ingestão da R4, são sete conexões por instância com os padrões. SIGTERM aguarda o
job corrente; interrupção abrupta é recuperada pelo heartbeat e pela tarefa de
reconciliação a cada minuto. A reconciliação tem prioridade acima da ingestão.

Somente falhas transitórias são reagendadas: oito execuções no máximo por job,
com esperas 30, 60, 120, 240, 480, 600 e 600 segundos. Pedidos sem job ativo são
reenfileirados no máximo três vezes; depois terminam com erro_interno e sem bytes.
Cada escrita verifica o job vigente para impedir publicação por execução obsoleta.

## Limites do processo de ingestão (R4)

Parse e ingestão executam num filho Linux iniciado com `multiprocessing.spawn`.
O filho monta os mesmos `IndexingPipeline` e `Ingestor` públicos usados pela
entrada `ingest_document`, incluindo verificação de injeção, reserva, embeddings,
publicação e recibos. A fábrica importável padrão é `GeminiModels`; apenas os
testes injetam sua fábrica externa. Engines/conexões não são herdados do pai.
O pool do filho tem uma conexão por job: orçamento máximo padrão do worker passa
a sete conexões Postgres (seis no pai, uma no filho). Bibliotecas numéricas do
filho ficam com uma thread para conter a memória virtual, sem trocar modelo.

| Variável | Padrão | Limite |
| --- | --- | --- |
| WORKER_MEMORY_BYTES | 4294967296 | RLIMIT_DATA, dados/heap e mmap anônimo no Linux |
| WORKER_ADDRESS_SPACE_BYTES | 17179869184 | RLIMIT_AS, teto de 16 GiB para mapeamentos virtuais |
| WORKER_CPU_SECONDS | 300 | RLIMIT_CPU |
| WORKER_FILE_BYTES | 20971520 | RLIMIT_FSIZE por arquivo escrito no filho |
| WORKER_WALL_SECONDS | 600 | Prazo do supervisor; kill e join ao esgotar |
| WORKER_DOCUMENT_TIMEOUT | 300 | document_timeout da Docling |
| WORKER_MAX_NUM_PAGES | 1000 | max_num_pages da conversão |
| WORKER_MAX_FILE_SIZE | 20971520 | max_file_size da conversão |
| WORKER_TMPDIR | /tmp/training-worker-UID | Raiz privada 0700 |

Valores numéricos devem ser positivos. A configuração exige
`WORKER_CPU_SECONDS < WORKER_WALL_SECONDS < LEASE_SECONDS` (lease da ingestão: 900 s);
os padrões são 300 < 600 < 900 e igualdade ou inversão impede a partida. Os limites abrangem toda a ingestão no
filho, inclusive espera por modelos e indexação. Prazo integral vencido é timeout
transitório dentro das oito tentativas; mantém os bytes e, ao esgotar, termina
`falhou/indisponibilidade_temporaria`. CPU, memória, FSIZE, morte sem diagnóstico
ou falha do supervisor/IPC terminam `falhou/erro_interno`, sem retry automático.
Nenhum desses eventos demonstra arquivo inválido ou causa de fornecedor.
`recusado/arquivo_invalido` exige erro específico de conteúdo/parse ou validação;
`PARTIAL_SUCCESS` continua sendo falha de parse. A Docling ainda encapsula erros
amplamente como falha_no_parse: a separação desses erros é limitação adjacente.
Após kill, a reserva pode ficar ativa até vencer a lease; Busy consome tentativas,
sem liberar reserva à força nem reiniciar contadores. O filho é morto também
quando o pai morre (PDEATHSIG); o supervisor sempre recolhe o PID.
Isso limita recursos, sem alegar isolamento de credenciais, syscall ou namespace.

O arquivo temporário usa sempre `documento` + extensão detectada; o nome de envio
fica nos metadados e não participa de caminhos do sistema de arquivos. A raiz
não aceita symlink e pertence ao UID do worker. Na partida, resíduos são removidos;
um lock por job preserva arquivos de outros workers ainda ativos. O pai remove
sua pasta de job ao terminar, mesmo ao matar o filho.

`claim` grava a tentativa. `touch` e `finish` verificam `(job_id, attempt)`, para
que uma execução antiga do mesmo job não finalize a tentativa mais recente.
A reconciliação usa só queueing_lock e SKIP LOCKED; sua recuperação de heartbeat
roda antes de buscar jobs, inclusive se o worker anterior morreu durante ela.

## Retenção operacional

Apagar `document_request_content` remove o acesso lógico aos bytes na transação,
mas não é apagamento físico imediato: tuplas mortas/TOAST aguardam VACUUM e cópias
podem permanecer no WAL e nos backups até rotação/expiração. O operador deve
definir retenção e rotação de WAL/backups e manter autovacuum adequado.

O downgrade de `0007` recusa jobs ativos, mas **apaga o histórico finalizado da
fila** (`succeeded`/`failed` e eventos) quando permitido. O histórico de negócio
fica protegido pela recusa de downgrade da `0008` com pedidos existentes.
`0008` recebeu o campo attempt antes de qualquer aplicação em produção, por
orientação do coordenador; só havia bancos descartáveis já removidos.

### Calibração R5 de memória e erros do filho

O teto antigo de 4 GiB de espaço virtual recusava PDFs legítimos na máquina
com CUDA. A sondagem das fixtures reais mediu pico virtual de 14.102.589.440
bytes no PDF e 4.008.353.792 no DOCX; pico residente de aproximadamente
2,47 GiB e 0,75 GiB, respectivamente. `calibracao-memoria-r5.json` preserva a
medição isolada anterior à mudança, sob RLIMIT_AS de 64 GiB para medir o pico.
O padrão agora limita dados/heap a 4 GiB (`RLIMIT_DATA`) e espaço virtual a
16 GiB (`RLIMIT_AS`), com margem sobre os mapeamentos medidos. RLIMIT_DATA
não é um limite exato de RSS e exclui mapeamentos compartilhados de bibliotecas;
o deploy deve complementar com limite de memória do contêiner/cgroup.
Não houve aumento ilimitado de memória nem troca de modelo ou da Docling.

Erros crus de rede/banco no filho usam a mesma tabela explícita do protocolo:
OperationalError/ConnectionError e errnos de recurso são storage transitório,
TimeoutError é timeout transitório. Apenas categoria/flag retornam ao pai;
nenhum DETAIL é transportado. Execução cercada (touch/finish=False) encerra sem
levantar IngestaoTransitoria nem solicitar nova tentativa.
