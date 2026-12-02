# T-039 R2 — correções A1/A2 e prova real única

Executor: openai / rag-backend; dispatch `ctx_e835d54be577`. Escopo: A1 e A2 da revisão anthropic. Sem commit, dependência nova, alteração de prompts/modelos/parâmetros de geração ou casos aprovados.

## A1 — timeout normal preservado, sem fatiamento

Status: **Passou** nos casos e na execução descritos abaixo, pendente de revisão independente.

`request_http_options` passa a usar `min(timeout_normal, prazo_restante)`, em vez de dividir por `2*attempts`. O mesmo timeout normal vale para uma ou três tentativas: 60 s por padrão. O orçamento guarda separadamente timeout por requisição e deadline; quando há um turno, todas as operações herdam seu deadline absoluto. Não se reserva uma fração fixa do prazo para tentativas futuras. Fora de um turno, permanece o prazo local da operação isolada.

O timeout do ADK acompanha o prazo total restante, enquanto cada requisição mantém seu timeout normal; o laço LiteLLM limita cada chamada ao menor entre normal e restante. A espera nativa mantém backoff/jitter e teto, limitado pelo prazo restante sem divisão pelo número de tentativas.

No caminho síncrono do embedding, o transporte HTTPX real verifica prazo durante a leitura e após erros; antes de devolver um transitório ao SDK, confere se a próxima espera máxima ainda cabe. Se não cabe, interrompe sem deixar o SDK dormir depois do prazo. SDK Gemini continua dono do retry nativo, sem segundo laço, sem dublê no produto. Tentativas e esperas respeitam o mesmo orçamento observado nos testes de corte.

`ModelSettings` passa a ler LLM_TIMEOUT_SECONDS também para embedding/juiz de ingestão, com padrão 60 e validação de valor finito positivo; a geração já lia essa variável. .env.example documenta o timeout normal. A representação numérica padrão do timeout do juiz foi mantida em 60 para não mudar seu fingerprint apenas por converter int em float. Não se alteraram retry_policy/config_version nem os setups de avaliação; attempts=1 recebe os mesmos 60 s, sem o corte anterior de 30 s.

## Casos e focal única

Novo arquivo, escrito antes do produto: `packages/generation/tests/test_retry_timeout_a1.py`, oito casos parametrizados:

- attempts=1 e attempts=3 preservam 60 s, respeitam um turno com 9 s restantes e aceitam timeout configurado de 24 s;
- respostas de transporte saudáveis com espera real de 15 s, tanto no ADK quanto no embedding, terminam com uma requisição;
- prazo restante de 150 ms corta requisição em andamento (servidor de teste espera 2 s), sem repetição e sem extrapolar a tolerância de agendamento do caso;
- erro 503 no embedding, com prazo insuficiente para backoff, não faz o SDK dormir além desse prazo;
- LLM_TIMEOUT_SECONDS=24 chega à configuração do embedding.

Somente transporte de modelo é simulado dentro dos testes; SDK/Runner/ADK são reais. A simulação saudável de 15 s não é uma chamada ao provedor real.

Comando único, chaves vazias e sem chamadas pagas:

```sh
GEMINI_API_KEY='' OPENROUTER_API_KEY='' HF_HUB_OFFLINE=1 LITELLM_LOCAL_MODEL_COST_MAP=True uv run pytest packages/generation/tests/test_retry_timeout_a1.py packages/generation/tests/test_retry_t039.py packages/generation/tests/test_geracao_agentes.py packages/generation/tests/test_geracao_transporte.py packages/llm/tests/test_models.py -q
```

Resultado em pytest-r3.txt: **Passou**, `129 passed, 2 skipped, 10 warnings in 75.05s`, exit 0. Os skips são os casos de modelo real sem GEMINI_API_KEY; a prova paga foi executada depois, separadamente. Avisos de limpeza automática do pytest em diretórios de backups de outra tarefa foram preservados sem apagar recursos alheios.

O nome solicitado pytest-r3.txt já continha a complementar histórica de cinco casos da primeira entrega. Antes da nova focal, seu conteúdo foi preservado integralmente em pytest-r3-pre-a1.txt, com SHA256 em preservacao-pytest-r3.txt. O relatório histórico foi atualizado para referenciar esse nome. Não se substituiu a falha histórica de coleta ou o resultado de outras focais.

## A2 — separar evidência simulada de evidência real

Status: **Passou** na documentação. `relatorio.md` foi corrigido explicitamente:

- 503→200 e a conclusão do turno sob essa sequência foram provados no teste local com transporte de modelo simulado.
- O turno pago original registrou E4=1 e primeira E8=2, sem status intermediário capturado. Não provou E4 503→200 nem recuperação real de 503. A latência é compatível com o timeout local curto apontado por A1, mas não estabelece a causa da repetição.
- A mensagem de commit antiga não foi reescrita; esta nota e a revisão são a correção documental, sem atribuir um 503 não observado ao provedor.

A nova execução real abaixo também não recebeu erro transitório registrado e não demonstra recuperação real de 503. Demonstra apenas o caminho saudável, com os contadores e tempos efetivamente observados. A robustez sob falha continua sendo evidência controlada dos testes.

## Prova real única após A1

Status: **Passou**, em real-r2.txt, real-r2/manifest.json e real-r2/chat-diagnostico.json. Mesmo roteiro e documento da T-028, executado uma vez:

```sh
uv run python governanca/mudancas/2026-11-30-apps-worker-upload/evidencias/T-028/roteiro-real-r4.py --output-dir governanca/mudancas/2026-12-01-deploy-producao/evidencias/T-039/real-r2
```

Um upload HTTPS pela API retornou 202. Worker real com processo filho e limites padrão terminou pronto/succeeded na primeira tentativa, sem bytes, reenfileiramento ou pontos duplicados. Chat CLI confiável do mesmo dono terminou ok, um turno, duas citações persistidas e fontes da versão ingerida. Não é prova do endpoint HTTP /chat. OpenRouter foi alcançada em E10, sem 402. Langfuse desligado, chaves somente do .env, sem impressão ou dublê; nenhum retry manual para obter sucesso.

| Etapa | Tentativas de transporte | Tempo observado (s) |
| --- | --- | --- |
| E2 | 1 | 4,620 |
| E3 | 1 | 1,933 |
| E4 | 1 | 1,971 |
| E8 | 1 | 2,069 |
| E10 | 1 | 9,982 |

Nenhuma requisição de 15 s foi observada no provedor real nesta rodada: o caso de 15 s é exclusivamente local/simulado. A prova real mostra E4/E8 com uma tentativa, sem erro registrado; não permite generalização de disponibilidade ou latência do fornecedor.

Run `65316ef036364c21a4f0ffb5a9922b80`; pedido `d3bdfcde-f87f-4222-a280-adb99e4788f4`; versão `b143962e-8ca0-4951-83b3-f4620d96321c`; turno `bc92e1b4526a460186cd5e1f9f1cee87`; trace `77552527621a4b78968766e3533e9e58`. Início 14:12:56Z, fim 14:13:51Z em 2026-12-02. git_head do roteiro `e3b74a865737c1116c8a49c863ae7f6fb16cc56f`; como A1 não foi commitado, os hashes da árvore usada estão em snapshot-r2.json. Tentativas e tempos foram anexados também a real-r2.txt, sem modificar os artefatos brutos anteriores.

API parada; TLS/temporários, banco e container Qdrant exclusivos removidos, conforme manifesto. Nenhuma infraestrutura compartilhada foi derrubada. Conferência de artefatos sem valores sensíveis do .env encontrados. Provas anteriores preservadas.

## Condição C1 adicional da T-028

A mensagem `msg_5fb3a0600cd1` pediu uma suíte única apps/worker + packages/lineage no HEAD. Foi executada antes de aplicar qualquer alteração de produto A1, preservando o estado carregado pela suíte:

```sh
uv run pytest apps/worker packages/lineage -q -rs
```

Status: **Passou**. `271 passed, 7 warnings in 286.34s`, exit 0, zero skips e **nenhuma falha**. Chaves GEMINI_API_KEY/OPENROUTER_API_KEY vazias; Postgres/Qdrant descartáveis reais, sem chamadas pagas. Saída em evidencias/T-028/pytest-final-head.txt, com HEAD `7ee448cdf1a4da61fff83efc427ab74b8dcea4dd` no topo; congelados em casos-intactos-final.txt, iguais aos hashes vigentes; resumo em relatorio-final-head.txt. Nenhum retry dessa suíte.

Esse é o HEAD do início da execução C1, não se afirma identidade com commits posteriores feitos em paralelo nem que essa suíte tenha exercitado A1. A focal A1 posterior acima prova o código modificado. Os sete avisos foram preservados; não houve falhas a listar.

## Status e arquivos

| Item | Status | Evidência |
| --- | --- | --- |
| A1 | Passou | Teste novo, focal e turno real único com E4/E8=1 |
| A2 | Passou | Correção de relatorio.md e distinção explícita neste relatório |
| Casos aprovados T-039 | Passou | casos-intactos-r2.txt, dois hashes idênticos ao frontmatter |
| Congelados T-028 / C1 | Passou | casos-intactos-final.txt e saída única de 271 testes |
| Governança | Passou | validador-r2.txt |
| Bloqueio inicial de disco | Bloqueado | Escrita inicial falhou antes de alterar produto; resolvido pela coordenação liberando espaço; teste de 0 bytes reescrito antes do produto |
| Outras focais, prova real adicional, build/lint, commit | Não executado | Fora do despacho |

Produto: packages/llm/src/training_llm/{retry.py,__init__.py}, packages/generation/src/training_generation/agents.py e .env.example. Teste novo: test_retry_timeout_a1.py. Não alterei os dois testes aprovados, evals, prompts, modelos, parâmetros de geração, contratos, migrações, Dockerfiles ou frontmatter. Mudanças concorrentes de outras tarefas no workspace foram preservadas.

A3/A4/A5 da revisão não eram objeto desta correção A1/A2. A política existente do laço explícito ao faltar prazo e a inclusão da política no fingerprint do juiz não foram redesenhadas. Decisões remanescentes e revisão independente ficam com a coordenação; não se infere gate G4.
