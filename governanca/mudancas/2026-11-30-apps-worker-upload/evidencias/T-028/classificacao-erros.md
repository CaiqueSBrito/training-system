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
| OSError e subclasses conhecidas de E/S, incluindo ConnectionError e FileNotFoundError | storage | True |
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
| OSError, sqlalchemy.exc.OperationalError, psycopg.OperationalError sem wrapper | storage | transitório | mantém; esgotado falhou / indisponibilidade_temporaria |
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
