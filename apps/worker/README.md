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
máxima de 10 s. São seis conexões por instância com os padrões. SIGTERM aguarda o
job corrente; interrupção abrupta é recuperada pelo heartbeat e pela tarefa de
reconciliação a cada minuto. A reconciliação tem prioridade acima da ingestão.

Somente falhas transitórias são reagendadas: oito execuções no máximo por job,
com esperas 30, 60, 120, 240, 480, 600 e 600 segundos. Pedidos sem job ativo são
reenfileirados no máximo três vezes; depois terminam com erro_interno e sem bytes.
Cada escrita verifica o job vigente para impedir publicação por execução obsoleta.
