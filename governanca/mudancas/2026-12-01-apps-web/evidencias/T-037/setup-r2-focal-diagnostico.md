# Diagnóstico focal dos dois erros de setup da reavaliação R2

| Evidência | Status | Resultado |
| --- | --- | --- |
| Única execução focal autorizada | Passou | 2 passed in 32.08s, exit 0; saída completa em setup-r2-focal.txt |
| Falha histórica da suíte R2 | Falhou | Preservada: 217 passed, 2 ERROR de setup, exit 1, 220.10s; setup-r2-diagnostico.txt não contém o traceback original |
| Diagnóstico da causa original | Bloqueado | Não reproduzida nesta focal; traceback histórico ausente |
| Código/casos alterados pelo worker | Não se aplica | Diagnóstico somente; nenhum código ou caso editado |
| Validador inicial | Falhou | Três hashes divergentes de casos da T-033, fora do escopo; nenhum ajuste pelo worker |

Foram executados somente os dois nós pedidos, uma vez, com -rA --tb=long --show-capture=all. API_ATTEMPT_KEY_SECRET e API_CSRF_SECRET foram gerados independentemente em memória, 64 bytes ASCII cada; os valores não foram registrados. Não houve nova tentativa nem execução da suíte completa.

Ambos os testes passaram e **ambos** capturaram no setup o aviso `Chat indisponível categoria=ValueError`. A coexistência do aviso com sucesso mostra que esse aviso isolado não identifica a causa dos erros históricos. Pela leitura do setup, o lifespan tenta compor o runtime de produção e registra sua indisponibilidade; a fixture chat_box instala depois sua fábrica controlada para testes. Essa observação de fluxo não atribui causa ao erro original, não identifica qual configuração gerou o ValueError e não demonstra que o ambiente histórico era equivalente.

Não se confirma configuração ausente na fixture, disputa de Docker, defeito de produto ou qualquer outra hipótese histórica. Não há correção proposta com base nesta focal, pois ela não reproduziu a falha. O resultado desta execução não converte a falha da suíte histórica em Passou nem substitui sua evidência. Para atribuição causal ainda falta o traceback original ou uma reprodução autorizada que efetivamente falhe com captura completa.

Validador inicial (fora do escopo deste diagnóstico): hashes aprovados divergentes em infra/tests/test_dep_bd_papeis.py, infra/tests/test_dep_bkp_backup.py e infra/tests/test_dep_top_compose.py, todos da T-033. O git log inicial já registrava autorização de ajuste do harness da T-033; cabe ao coordenador reconciliar os hashes, sem ação deste worker.

Snapshot SHA-256 de teste/apoios e código da API capturado antes da focal: setup-r2-focal-snapshot.json. Todos esses arquivos permaneceram intactos ao final.

Sem commit, push, dependência nova ou execução de helper workers.
