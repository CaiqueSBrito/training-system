# T-039 — DEP-RES-001 e B6 da T-033

Nota A2 (rodada A1/A2): os resultados históricos abaixo são preservados, mas a entrega original foi reprovada por A1; status ok do turno pago não demonstra recuperação de 503. A prova controlada de 503→200 usou transporte simulado em teste local.

Executor: openai / rag-backend. Sem commit. Produto e casos novos antes da focal; chaves do .env nunca impressas. Prova real única concluída com sucesso. Não se declara uma nova suíte integral no snapshot final: as complementares foram estritamente delimitadas pela coordenação e preservam falhas anteriores.

## Decisões e implementação

A mensagem `msg_143f0ec25b15` autorizou explicitamente o desenho: retry nativo completo no Gemini/ADK/embedding e laço próprio nos juízes LiteLLM, com num_retries=0/max_retries=0 no transporte interno, sem Router ou dependência nova. Motivo: o helper instalado do LiteLLM não oferece a combinação de filtragem de status por tentativa, jitter e limites configuráveis exigida pelo requisito.

`training_llm.retry.RetryPolicy` centraliza máximo total de tentativas (inclui a primeira), espera exponencial, jitter e códigos 408/429/500/502/503/504, além de falhas reconhecidas de conexão/timeout. Defaults 3 tentativas, espera inicial 1 s, teto 8 s, jitter até 1 s; faixa de tentativas 1–10. Demais HTTP 4xx, inclusive 400/402/403, interrompem o laço imediatamente, inclusive na sequência 503→402. Nenhum retry de validação de conteúdo é introduzido.

ADK e embedding usam HttpRetryOptions com attempts/initial_delay/max_delay/exp_base/jitter/http_status_codes. Hooks do transporte HTTPX real contam requisições sem conteúdo, chave ou mensagem do provedor; aiohttp é preterido nesse cliente para que os mesmos hooks possam observar o transporte. Callback do ADK atualiza apenas opções HTTP por chamada, sem alterar modelos, prompts, temperatura, schemas ou parâmetros de geração. A CLI e o runtime HTTP não reinstalam mais um cliente Gemini com attempts=1.

Há orçamento por operação e prazo compartilhado do turno via ContextVar, propagado em to_thread. Operações assíncronas são limitadas pelo tempo restante, o laço não espera quando não cabe nova tentativa e o embedding síncrono distribui conservadoramente o tempo restante entre timeouts de requisição e esperas nativas. O protocolo de conteúdo/linhagem e os limites do processo filho permanecem inalterados. Avaliações ficam com attempts=1, conforme decisão abaixo.

GenerationError ganhou attempts; spans registram `training.provider.attempts`; o diagnóstico do turno inclui provider_attempts por chamada lógica. O contador mede transporte real no SDK, distinguindo-o de admissão lógica do chat e de reparo de conteúdo. O orçamento de reparo existente não foi ampliado. O fingerprint do juiz de ingestão passa a incluir a política de transporte efetiva, com config version própria, preservando o prompt.

Configuração documentada em .env.example: LLM_RETRY_ATTEMPTS, LLM_RETRY_INITIAL_DELAY, LLM_RETRY_MAX_DELAY, LLM_RETRY_JITTER e CHAT_TURN_TIMEOUT_SECONDS (180 s). Attempts=1 desliga repetição; a política fica separada das oito tentativas do job do worker.

## B6: autenticação opcional no Qdrant

ModelSettings lê QDRANT_API_KEY opcional, com repr=False e ausência representada por None. api_key chega aos três pontos de composição de produção: IndexingPipeline.from_env, ChatRuntime da API e ingest_child do worker. CLIs que usam IndexingPipeline herdam essa composição. A busca também encontrou usos em testes, provas e sandboxes de avaliação, que criam seus próprios servidores descartáveis; não se alteraram os casos congelados desses caminhos.

O teste novo B6 verifica passagem do valor ao cliente, ausência no repr/log e envio exclusivamente pelo header api-key, com e sem chave. A composição usa Qdrant descartável real; a observação isolada do header usa somente dublê do transporte HTTP dentro do arquivo de teste. Sem a variável, a prova real confirmou o caminho atual sem autenticação no servidor descartável.

## Escopo de avaliação e testes antigos

A mensagem `msg_f0662f424242` autorizou somente os dois setups reais de avaliação. evals/runner_geracao.py cria GenerationService com RetryPolicy(attempts=1); evals/runner_ressalvas.py cria GeminiModels com a mesma política. Imports locais estritamente necessários ficam junto desses setups. Diffs integrais em escopo-evals.txt; nenhum dataset, manifesto, limiar, modelo ou prompt foi alterado. Runners de avaliação não foram executados; essa parte requer também revisão google, papel dono.

Arquivos de teste alterados e motivo:

- Novo packages/generation/tests/test_retry_t039.py: transporte HTTP local com SDK/ADK reais; turno completo E4 503→sucesso; esgotamento, 429 com teto, 400/402/403 sem retry, 503→402, conexão, prazo, jitter, spans/GenerationError e embedding.
- Novo packages/ingestion/tests/test_qdrant_key_b6.py: chave opcional do Qdrant, composição real, header, repr/log.
- packages/generation/tests/conftest.py: env de testes antigos de orçamento fixa LLM_RETRY_ATTEMPTS=1; casos novos sobrescrevem para 3. Autorização na mensagem de desenho; sem modificar asserções.
- packages/generation/tests/test_chat_integration.py: somente _cli_harness, settings do dublê externo recebem retry=RetryPolicy(attempts=1) e timeout_seconds=60. T-021 tem casos_aprovados=[]; a correção pontual foi autorizada em `msg_21caff39decf`. Nenhuma asserção foi alterada.

Os quatro congelados da T-028 estão intactos, conferidos em casos-intactos.txt. Nenhum arquivo de contracts, Dockerfile, lock, dependência, frontmatter, spec ou prompt foi alterado por este executor.

## Provas e histórico preservado

| Verificação | Status | Evidência / resultado |
| --- | --- | --- |
| Casos novos antes do produto | Passou | Arquivos novos escritos antes da implementação dos caminhos correspondentes; complementos de cenário completo/conexão antes da focal |
| Focal inicial | Falhou | pytest.txt: colisão de conftest ao misturar API e geração; 2 erros de coleta, nenhum teste executado |
| Complementar autorizada, geração/LLM/B6 | Falhou | pytest-r2.txt: 229 passed, 2 skipped, 5 failed em 76.50 s |
| Complementar API inicial | Falhou | T-033/pytest-b6-apps.txt: 1 passed e 6 erros de setup, API_CSRF_SECRET ausente |
| Última complementar, somente cinco casos falhos | Passou | pytest-r3-pre-a1.txt: 5 passed em 6.88 s |
| Última complementar, somente seis casos API | Passou | T-033/pytest-b6-apps-r2.txt: 6 passed, 1 deselected em 7.78 s, CSRF sintético local |
| Nova suíte ampla depois dos setups corrigidos | Não executado | Proibida pela coordenação; não se reexecutaram casos que já tinham passado |
| Prova real única | Passou | real.txt e real/manifest.json: um upload, um worker, um turno; chat ok e fonte da versão ingerida |
| Governança | Passou | validador.txt: governança OK |
| Sigilo/congelados | Passou | snapshot.json, casos-intactos.txt e conferência local de artefatos sem valores sensíveis do .env |
| RAGAS/calibração, build/lint/formatters, commit | Não executado | Fora desta prova; avaliações mantêm execução única no setup |

A primeira repetição complementar foi autorizada em `msg_40c0b1dc962a`, separando processos para evitar conflito de conftest. A última, em `msg_21caff39decf`, limitou-se a setups e transportes de teste, sem tocar produto nem asserções. As cinco falhas foram: settings incompletos no harness CLI (2); rota batchEmbedContents não reconhecida por caixa no servidor de teste (1); QdrantLocal sem índices de payload exigidos pela composição (2). Correções: campos de configuração faltantes, comparação casefold da rota, Qdrant Docker descartável. As falhas originais permanecem anexadas. Avisos de limpeza do pytest em backups de outra tarefa não foram tratados apagando recursos alheios.

A focal inicial usou geração, LLM, B6 e revisão API juntos. A r2 separou API; geração excluiu somente test_geracao_real.py e usou GEMINI_API_KEY/OPENROUTER_API_KEY vazias, HF_HUB_OFFLINE=1 e LITELLM_LOCAL_MODEL_COST_MAP=True. Os dois skips foram de modelos reais sem chave. Nenhuma chamada paga ocorreu nas focais.

## Prova real do turno e limites da conclusão

Comando executado uma única vez, após a última complementar:

```sh
uv run python governanca/mudancas/2026-11-30-apps-worker-upload/evidencias/T-028/roteiro-real-r4.py --output-dir governanca/mudancas/2026-12-01-deploy-producao/evidencias/T-039/real
```

Saída integral e resumo de tentativas em real.txt. Mesmo roteiro e documento de quatro parágrafos da T-028, sem dados pessoais, Langfuse desligado e prompts offline aprovados. Nenhuma mudança no roteiro para obter sucesso. Chaves reais somente do .env. Upload pela API HTTPS autenticada retornou 202; worker real com filho e limites padrão terminou pronto/succeeded na primeira tentativa, bytes ausentes, um chunk/um ponto autorizado. Chat CLI do mesmo dono concluiu ok, um turno e uma citação, fontes pertencentes à versão c0242107-7783-4073-a1af-d684c9277494. Run 2f6fcd09919f41408471545a7c8e1a71; turno 10a8061ca1fb414b80ec7d7f7de0d42d; trace dbe7c5bd144dd14541b0226ceab724fd.

Contagens reais: E3=1, E2=1, E4=1, primeira E8=2, E8 seguinte=1, E10=1. A segunda E8 é outra chamada lógica do orçamento existente de reparo; não se confunde com as duas requisições de transporte da primeira. Não se infere o status HTTP da falha intermediária de E8 a partir da contagem: o diagnóstico registra tentativas e não o corpo da resposta. A recuperação específica de 503 está comprovada SOMENTE no teste local de turno completo, com transporte de modelo simulado respondendo 503 e depois 200. O turno com provedores reais registrou E4=1 e E8=2 na primeira chamada lógica, sem registrar o status da tentativa intermediária: NÃO comprova 503→200 real. A revisão A1 identificou que o corte local de cerca de 10 s pode ter causado essa repetição em E8; a duração é compatível com isso, mas a causa não foi capturada. O turno pago comprovou apenas a conclusão funcional com fontes naquele snapshot, sem demonstrar recuperação de 503 nem correção dos timeouts.

OpenRouter foi alcançada em E10, sem 402. Todos os recursos exclusivos foram removidos (API, TLS/temporários, banco e container Qdrant); recursos compartilhados e provas T-028 real-r4/r5 foram preservados. snapshot.json fixa os hashes do produto não commitado e dos testes usados, porque o git_head do roteiro por si só não identifica alterações da árvore de trabalho.

Próximos passos: revisão anthropic de implementação/testes; revisão google dos dois setups de evals; revisão de segurança conforme coordenação. Não se infere gate G4 ou aceite humano.

## Referências técnicas consultadas

- [Google SDK: implementação nativa de HttpRetryOptions](https://github.com/googleapis/python-genai/blob/main/google/genai/_api_client.py), conferida também no SDK instalado: filtros de status/conexão, espera exponencial e jitter.
- [LiteLLM: política e distinção entre num_retries/max_retries](https://docs.litellm.ai/docs/routing), confrontada com o código instalado de utils.py/main.py; a diferença do helper motivou a decisão explícita de laço próprio.
