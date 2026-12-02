# T-034 — diagnóstico do timeout no caso T-013

O skip autorizado da fixture T-038 foi aplicado separadamente, com diff e hashes em evidencias/T-038/alteracao-casos-ci.txt. A decisão posterior autorizou ajustar somente a expectativa do timeout efetivo e acrescentar um caso de prazo curto; o registro está em alteracao-caso-t013.txt.

## Evidência contratual e caminho atual

`governanca/mudancas/2026-11-24-correcao-integral-ressalvas/evidencias/T-013/casos.md` descreve o caso como verificação da "configuração e prompt realmente enviados contra hashes". O caso captura kwargs de litellm.completion e exige `captured['timeout']==60`, além de comparar modelo, temperatura, response_format e hashes.

O produto atual distingue dois valores:

- `_judge_request_configuration()['timeout']` usa o timeout configurado (`ModelSettings.timeout_seconds`, 60 por padrão). `injection_judge_spec` calcula a assinatura dessa configuração declarada e da política de retry; o valor permanece estável entre chamadas.
- `judge_injection` abre call_budget e `retry_sync` envia `min(timeout_configurado, prazo_restante)` ao transporte. O relógio já avançou alguns microssegundos, portanto a primeira chamada fora de um turno recebe aproximadamente 59,999 s, e dentro de um turno curto pode receber muito menos.

Logo, o produto já registra o configurado e envia o efetivo. A falha não é arredondamento da assinatura: o teste inspeciona diretamente o argumento de transporte, não o valor persistido no metadado. Não há como manter simultaneamente a igualdade literal capturada de 60 e enviar o efetivo de 59,999, sem alterar o teste ou a semântica de deadline aprovada na T-039.

## Conclusão para decisão

A expressão original "realmente enviados" é anterior ao timeout efetivo dinâmico da T-039. Para separar configuração estável de orçamento operacional, a expectativa literal do caso está desatualizada. Proposta mínima: manter a verificação explícita do timeout configurado igual a 60 no método de configuração e verificar que o argumento enviado é positivo e não excede 60; preservar modelo, temperatura, num_retries, esquema, prompt e todas as verificações de hashes. Um caso novo pode provar que um turno com prazo menor envia esse prazo e não altera o fingerprint configurado.

Se a decisão for que o fingerprint deve identificar cada timeout efetivo por tentativa, isso exige outra interface de auditoria: o spec é calculado antes do transporte e as tentativas podem ter prazos distintos. Não é correto fingir que o valor configurado já constitui hash de todos os kwargs efetivos.

A decisão autorizou manter a configuração declarada em 60, validar o timeout enviado no intervalo positivo até 60 e acrescentar o caso de prazo curto com fingerprint estável. O caso T-013 atualizado e o novo caso passaram na focal junto com a suíte afetada; registro em pytest-causas-ci.txt. Nenhum produto foi alterado nesta tarefa. Governança do início: Falhou por hashes divergentes preexistentes na T-033/T-035, sem alteração desses arquivos. Não há commit ou chamada paga.
