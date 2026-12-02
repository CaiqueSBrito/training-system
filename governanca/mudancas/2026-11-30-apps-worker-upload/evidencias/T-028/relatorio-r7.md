# T-028 — R7: semântica dos limites integrais

Executor: openai / rag-backend. Decisão: Alternativa A, delegação humana registrada em `tarefas/T-028.md:77`, proposta `proposta-r4-3.md` aprovada tecnicamente por google. Sem commit.

## Alterações e resultado por item

| Item | Status | Evidência / comportamento |
| --- | --- | --- |
| Testes primeiro | Passou | Novo `apps/worker/tests/test_worker_r7_semantica_limites.py` escrito antes das alterações de produto; sem execução intermediária, conforme despacho |
| Limites integrais preservados | Passou | Ingestão inteira permanece no filho spawn; teste lê RLIMIT_DATA, RLIMIT_AS, RLIMIT_CPU e RLIMIT_FSIZE reais e confere os mesmos valores; nenhum teto padrão foi alterado |
| Prazo integral | Passou | Supervisor mata/recolhe o filho e emite `WallTimeExceeded`; worker classifica timeout transitório. Caso atinge etapa de embedding posterior ao parse real, comprovada por marca em tmp_path |
| CPU/memória/FSIZE | Passou | Limites realmente acionados em filho; categoria internal definitiva, `falhou/erro_interno`, sem imputar arquivo inválido. Casos de job verificam pedido final e exclusão dos bytes |
| Morte indeterminada e comunicação ausente/inválida | Passou | Saída anormal e saída 0 sem resposta passam por filho real; retorno não serializável termina internal. Falhas de start/join/leitura/decodificação de IPC são sanitizadas como ResourceRejected. Não se atribui causa OOM/CPU a SIGKILL |
| Conteúdo inválido específico | Passou | Código conhecido de parse mantém recusa; PDF estruturalmente inválido percorre parser real e termina `recusado/arquivo_invalido` |
| Tentativas e bytes | Passou | Sete execuções transitórias mantêm estado processando/bytes e permitem retry; oitava encerra `falhou/indisponibilidade_temporaria` e apaga bytes. Estratégia nega retry na oitava; pedido encerrado não ressuscita |
| Documentação | Passou | README do worker e classificacao-erros.md atualizados com alcance integral, categoria timeout/internal, preservação de lease e limitações |
| Focal final única | Passou | 126 passed in 252.12s (0:04:12), exit 0; saída integral em pytest-r7.txt |
| Casos congelados | Passou | Quatro SHA256 em casos-intactos-r7.txt idênticos aos vigentes em casos-intactos-r5.txt |
| Governança | Passou | validador-r7.txt: governança OK, 10 mudanças, 38 tarefas, 48 requisitos |
| Build/lint/formatters/verificações intermediárias | Não executado | Despacho proibiu verificações intermediárias; uma única execução final de pytest |
| Chamada real a modelos | Não executado | Fora do escopo; dublês de modelos exclusivamente nos arquivos de teste, credenciais vazias na execução |
| Commit | Não executado | Não autorizado |

## Prova e cobertura

Comando único de pytest (saída stdout/stderr redirecionada a `pytest-r7.txt`):

```sh
GEMINI_API_KEY='' OPENROUTER_API_KEY='' HF_HUB_OFFLINE=1 uv run pytest apps/worker/tests/test_worker_r7_semantica_limites.py apps/worker/tests/test_worker_security_r4.py apps/worker/tests/test_worker_r5.py apps/worker/tests/test_worker_classificacao.py apps/worker/tests/test_worker_documentos.py apps/worker/tests/test_worker_config.py -q
```

Os 15 casos novos cobrem oito eventos em filho real (prazo, memória, CPU, FSIZE, morte anormal, resposta ausente, resultado não serializável, erro específico de parse), leitura dos quatro limites, sequência de tentativas até encerramento, quatro términos definitivos de job e recusa do PDF corrompido. Postgres e Qdrant das fixtures são reais e descartáveis; nenhuma infraestrutura compartilhada foi derrubada. Dublê BudgetModels e sondas existem somente no arquivo de teste novo.

O caso de esgotamento começa com timeout confirmado após parse. O kill deixa a reserva real ativa; tentativas subsequentes podem encontrar IngestionBusy até a lease vencer e consomem o orçamento normal de tentativas. A prova não força liberação de reserva, não espera os 900 segundos da lease e não afirma oito timeouts integrais consecutivos. Verifica a retenção/remoção dos bytes e o fim na oitava execução pela política vigente.

SHA256 do arquivo novo: `cbaa948f5ab26a7338a76547d1a82e0deab342e7ef3f0f8392604c2234b0cbcc`.

## Arquivos e limites da entrega

Produto alterado: `apps/worker/src/training_worker/isolation.py` e `jobs.py`. `WallTimeExceeded` deriva de `ResourceRejected` para preservar a captura genérica existente; a classificação específica vem antes da genérica. ResourceRejected agora denota falha de execução/supervisão definitiva e não recusa do documento.

Teste novo: `apps/worker/tests/test_worker_r7_semantica_limites.py`. Fora dos quatro congelados, `test_worker_security_r4.py` recebeu a expectativa de memória `falhou/erro_interno` e dois nomes foram alinhados: a antiga expectativa de recusa contradizia a decisão semântica R7. A sondagem antiga continua exigindo contenção real dos recursos.

Documentação alterada: `apps/worker/README.md` e `classificacao-erros.md`. Evidências novas: `pytest-r7.txt`, `casos-intactos-r7.txt`, `validador-r7.txt` e este relatório. Contracts, ingestion, Dockerfiles, migrações e frontmatter não foram alterados nesta entrega; mudanças concorrentes/preexistentes nessas áreas não fazem parte dela.

A Docling ainda encapsula amplamente exceções como falha_no_parse e PARTIAL_SUCCESS permanece nessa categoria; sua separação ambiental/conteúdo não foi autorizada nesta rodada. O orçamento permanece integral, não constitui sandbox de credenciais/rede e não comprova suporte ao máximo de páginas. Não houve calibração de tetos nem alteração de lease, fencing, backoff, oito tentativas ou limite de reenfileiramentos. A atualização do design, se necessária, e a revisão independente cabem à coordenação; nenhum gate/aceite foi inferido pelo executor.
