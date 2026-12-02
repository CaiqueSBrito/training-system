# T-028 — classificação explícita de falhas

Decisão humana (2026-12-01): "1. Cada erro deve ter um tratamento devido e seu
código correspondente". Casos novos escritos antes do código em
`packages/ingestion/tests/test_classificacao_falhas.py` e
`apps/worker/tests/test_worker_classificacao.py`. Quatro casos G3 intactos.

## Exceção da ingestão → categoria → repetição

| Exceção (ordem de classificação) | Categoria | Retryable |
| --- | --- | --- |
| IngestionStageError | category já declarada | retryable já declarado |
| InjectionJudgeError(provider/invalid_output/timeout/configuration) | mesmo kind | flag/status_code declarados |
| InjectionJudgeError(unsafe_logging ou kind não reconhecido) | configuration | flag/status_code declarados; worker usa definitivo quando flag é None |
| TimeoutError | timeout | True |
| PermissionError | conflict | False (antes de OSError) |
| ConnectionError | storage | True |
| OSError com errno EIO, ENOSPC, EAGAIN, EMFILE ou ENFILE | storage | True |
| Demais OSError, inclusive FileNotFoundError/ENOENT, EINVAL, ENAMETOOLONG e EISDIR | internal | False |
| sqlalchemy.exc.OperationalError | storage | True |
| psycopg.OperationalError | storage | True |
| RuntimeError, ValueError, KeyError, AssertionError e qualquer exceção sem classe reconhecida | internal | False |

O fallback internal é explícito e definitivo; nunca converte bug em storage.
IngestionError permanece uma recusa de parse repropagada pelo protocolo, e
IngestionBusy/IngestionLeaseLost permanecem exceções de reserva/fencing próprias.
A ordem e as flags de todos os casos acima são verificadas pelos casos novos.

## Exceção no worker → categoria → pedido

| Exceção/resultado | Categoria interna | Tratamento | Estado/motivo |
| --- | --- | --- | --- |
| FormatoRecusado(m) | format | definitivo | recusado / m (formato_nao_suportado, arquivo_vazio, pacote_excede_limites ou arquivo_invalido) |
| IngestionError(formato_nao_suportado) | parse | definitivo | recusado / formato_nao_suportado |
| IngestionError(arquivo_vazio) | parse | definitivo | recusado / arquivo_vazio |
| IngestionError(falha_no_parse) | parse | definitivo | recusado / arquivo_invalido |
| IngestionError(documento_sem_texto) | parse | definitivo | recusado / documento_sem_texto |
| IngestionError(tabela_excede_teto ou teto_menor_que_codepoint) | parse | definitivo | recusado / conteudo_nao_suportado |
| IngestionError(dono_invalido ou tamanho_excedido) | configuration | definitivo | falhou / erro_interno |
| IngestionError(código desconhecido) | internal | definitivo | falhou / erro_interno |
| IngestionBusy | conflict | transitório | mantém processando e bytes; última execução falhou / indisponibilidade_temporaria |
| IngestionLeaseLost | stale_generation | transitório | mantém processando e bytes; última execução falhou / indisponibilidade_temporaria |
| IngestionStageError(provider) | provider | flag explícita, ou True quando None | transitório: mantém; esgotado falhou / indisponibilidade_temporaria; definitivo falhou / erro_interno |
| IngestionStageError(timeout) | timeout | flag explícita, ou True quando None | igual à linha provider |
| IngestionStageError(storage) | storage | flag explícita, ou True quando None | igual à linha provider |
| IngestionStageError(invalid_output) | invalid_output | flag explícita, ou False quando None | definitivo falhou / erro_interno; flag True segue política transitória |
| IngestionStageError(configuration) | configuration | flag explícita, ou False quando None | definitivo falhou / erro_interno; flag True segue política transitória |
| IngestionStageError(conflict) | conflict | flag explícita, ou False quando None | definitivo falhou / erro_interno; flag True segue política transitória |
| IngestionStageError(legacy_insufficient) | legacy_insufficient | flag explícita, ou False quando None | definitivo falhou / erro_interno; flag True segue política transitória |
| IngestionStageError(stale_generation) | stale_generation | flag explícita, ou False quando None | definitivo falhou / erro_interno; flag True segue política transitória |
| IngestionStageError(index_divergent) | index_divergent | flag explícita, ou False quando None | definitivo falhou / erro_interno; flag True segue política transitória |
| IngestionStageError(internal) | internal | sempre definitivo | falhou / erro_interno |
| IngestionStageError(categoria não reconhecida) | internal | definitivo | falhou / erro_interno |
| TimeoutError sem wrapper | timeout | transitório | mantém; esgotado falhou / indisponibilidade_temporaria |
| PermissionError sem wrapper | conflict | definitivo | falhou / erro_interno |
| ConnectionError, OSError nos cinco errnos de recurso, sqlalchemy.exc.OperationalError ou psycopg.OperationalError sem wrapper | storage | transitório | mantém; esgotado falhou / indisponibilidade_temporaria |
| OSError sem errno reconhecido | internal | definitivo | falhou / erro_interno |
| WallTimeExceeded (prazo integral confirmado pelo supervisor) | timeout | transitório | mantém processando e bytes; oitava execução falhou / indisponibilidade_temporaria |
| ResourceRejected (memória/CPU/FSIZE, morte sem diagnóstico ou falha do supervisor/IPC) | internal | definitivo | falhou / erro_interno |
| Exceção sem classe reconhecida | internal | definitivo | falhou / erro_interno |
| Resultado com chunks autorizados | sucesso | fim | pronto / sem motivo, versão mantida |
| Resultado sem chunks, decisão rule_block/judge_block | decisão bloqueada | fim | recusado / injecao_detectada, versão mantida |
| Resultado sem chunks sem decisão de bloqueio | decisão indisponível | fim | falhou / indisponibilidade_temporaria, versão mantida |
| attempts >= 8 antes do claim | execução esgotada | fim, aceita pendente | falhou / erro_interno, com fencing |
| Reconciliação: quarta ausência de job ativo | reenfileiramentos esgotados | fim, aceita pendente/processando | falhou / erro_interno |

Só IngestaoTransitoria atravessa a função de job para a estratégia de retry, sem
mensagem/cadeia do fornecedor. Exceções de infraestrutura que escapem durante
claim/touch/finish deixam o job failed e são recuperadas pela reconciliação
limitada, sem classificar erro de persistência como sucesso. Todos os términos
apagam o conteúdo na mesma transação e preservam registro, sha256 e versão.

## Ajustes históricos e integração do código internal

`test_indexing.py` (não congelado) simulava RuntimeError após upsert e esperava
storage; só essa expectativa foi atualizada para internal. A classificação real
de E/S agora também declara retryable=True em vez de None.

CHECKs reservation_error/job_error estendidos aditivamente em 0008 e tables.py,
sem modificar a migração 0003. Downgrade recusa registros internal para preservar
a história. ErrorCode em training_contracts.ingestao foi estendido pelo arquiteto antes da
prova única, com teste próprio e sem alteração deste worker em contracts. O caso novo
internal_is_persisted_without_repeating verifica a reserva e o job de linhagem
reais, além do pedido terminado; não permite falha silenciosa da auditoria.

## Revisão R4 — decisão explícita após A1/A2/S1

Esta seção substitui as linhas anteriores que classificavam OSError inteiro como
transitório. TimeoutError continua timeout/True, PermissionError conflict/False;
ConnectionError e OperationalError do banco são storage/True. OSError só é
storage/True para EIO, ENOSPC, EAGAIN, EMFILE e ENFILE. ENAMETOOLONG, EINVAL,
ENOENT, EISDIR e qualquer outro errno (inclusive ausente) são internal/False.
A tabela `_CATEGORIAS` vale apenas para IngestionStageError; IngestionBusy e
IngestionLeaseLost têm ramos específicos transitórios.

Decisão R7 (Alternativa A, delegação humana registrada na T-028) substitui a
classificação de orçamento da R4: o filho continua executando a ingestão inteira
sob os mesmos limites. Somente o vencimento do prazo confirmado pelo supervisor
vira `WallTimeExceeded`, categoria timeout transitória dentro das oito tentativas.
CPU, memória, FSIZE, término sem diagnóstico e falhas de supervisão/IPC são
`ResourceRejected`, categoria internal definitiva, `falhou/erro_interno`.
Não se deduz OOM ou CPU do SIGKILL nem indisponibilidade de fornecedor do prazo.
A palavra Rejected no nome interno preservado não significa recusa do documento.

`recusado/arquivo_invalido` depende de erro específico de conteúdo/parse ou
validação, não do orçamento. A Docling mantém PARTIAL_SUCCESS como falha_no_parse;
seu encapsulamento amplo de exceções é limitação adjacente não corrigida aqui.
Após kill a reserva pode permanecer até a lease vencer; Busy consome tentativas,
sem liberar reserva à força, reiniciar contadores ou alterar fencing. Bytes ficam
até o término e são apagados atomicamente; timeout esgotado usa o motivo público
existente indisponibilidade_temporaria sem afirmar causa do fornecedor.

Falha de persistência no pai deixa o job failed para reconciliação limitada,
mas só categoria/tipo e JobPersistenceFailure sanitizada entram no log. O filho
comunica apenas JSON limitado com categorias conhecidas, códigos de parse e
versão/contagem de chunks; não transmite texto, traceback ou DETAIL do banco.
