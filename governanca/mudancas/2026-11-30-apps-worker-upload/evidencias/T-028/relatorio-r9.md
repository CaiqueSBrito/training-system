# T-028 — R9: ressalvas R8 e prova real do caminho final

Executor: openai / rag-backend. Base: `6cb90ba61b905e671ad164eae116f8e0694cc8b6`. Sem commit. Não houve nova tentativa de prova real, chamada substituta ou dublê.

## Resultado por item

| Item | Status | Evidência |
| --- | --- | --- |
| R8-1, ramo de prazo R4 inequívoco | Passou | `test_R4_resource_limits_remain_enforced[wall]` exige WallTimeExceeded especificamente; CPU 20 s < prazo 25 s, espera 30 s. Demais ramos mantêm ResourceRejected e tetos anteriores |
| R8-3, documentação da ordem | Passou | README do worker e .env.example registram CPU < prazo < LEASE_SECONDS (900 s), defaults 300/600 e recusa de igualdade/inversão |
| Focal única dos testes afetados | Passou | pytest-r9.txt: 4 passed, 3 warnings in 35.76s; exit 0 |
| Upload HTTP real | Passou | real-r4/upload.json e manifest.json: cadastro 201, login 200, upload 202; sessão, CSRF e cookie Secure reais sobre HTTPS loopback com certificado verificado |
| Worker real com limites padrão | Passou | Uma execução CLI/uma tentativa do job; filho spawn, pedido pronto, job succeeded, requeues=0 e bytes removidos logicamente; limites completos no manifesto |
| Índice e autorização do mesmo dono | Passou | Um chunk e um ponto; versão pertence ao dono cadastrado; decisão efetiva allowed, revision=ack_revision e reserva ready, em autorizacao.json |
| WRK-ING-001, conclusão da prova com chat e fontes | Bloqueado | Gemini HTTP 503 em E2, juiz de entrada; chat retorna recusa/falha_do_juiz_de_entrada sem fontes. Não foi possível demonstrar o critério final do chat nesta execução |
| Consultas reescritas e recuperação | Não executado | E2 falhou antes da conclusão de E3/E4; consultas.json contém [] e chat-registros.json preserva plano/recuperacao null. Nenhuma consulta foi fabricada |
| OpenRouter / eventual 402 | Não executado | E10 não foi alcançada; nenhum HTTP 402 observado. A causa comprovada é Gemini 503, não crédito OpenRouter |
| Limpeza | Passou | API parada; certificado, chave TLS e temporários removidos; banco e Qdrant exclusivos excluídos. Recursos compartilhados preservados |
| Casos congelados | Passou | casos-intactos-r9.txt: quatro hashes idênticos à R8 |
| Governança | Passou | validador-r9.txt: governança OK, 10 mudanças, 38 tarefas, 48 requisitos |
| Sigilo | Passou | Captura com redação de credenciais/tokens; conferência local dos artefatos sem valores sensíveis do .env encontrados |
| Nova execução após falha, build/lint/formatters, commit | Não executado | Prova limitada a uma execução; nenhum retry para obter sucesso; demais ações fora do escopo |

O manifesto original da execução mantém `status=Falhou` e exit 1, pois o critério funcional exigia chat ok com fontes e não foi alcançado. Não foi reescrito para aparentar sucesso. `real-r4/verificacao.json` decompõe os passos e registra o bloqueio externo HTTP 503 comprovado por chat-diagnostico.json; o resultado integral desta tarefa não é apresentado como Passou.

## Focal

```sh
GEMINI_API_KEY='' OPENROUTER_API_KEY='' HF_HUB_OFFLINE=1 uv run pytest apps/worker/tests/test_worker_security_r4.py::test_R4_resource_limits_remain_enforced -q
```

A execução inclui os quatro ramos wall/memory/cpu/file com subprocessos e serviços descartáveis reais. Os três avisos são de limpeza automática do pytest em diretórios de backup de outra tarefa sob `/tmp/pytest-of-caique-brito/garbage-*` (Directory not empty), preservados na saída; nenhum desses recursos foi alterado por este worker. Nenhum caso congelado nem asserção de outro cenário foi modificado.

## Prova real única

Roteiro novo: `roteiro-real-r4.py`, adaptado dos runners existentes de T-028 e T-029. Não altera esses runners nem código da API. Comando executado uma vez:

```sh
uv run python governanca/mudancas/2026-11-30-apps-worker-upload/evidencias/T-028/roteiro-real-r4.py
```

Saída de orquestração em real-r4-execucao.txt. Artefatos exclusivos em real-r4; manifesto e verificacao.json incluem identidade sintética, pedido/job/versão, snapshot, limites, autorizações, hashes e limpeza. Documento Markdown de quatro parágrafos sobre membrana celular sem dados pessoais; SHA256 `fc8824e484ae871c80f2432d16d34f315fff96aadb5e4e73ccc7c0a1b8fc50aa`.

Run: `4d750a9ae378403ebad01c36ea6f4849`. Pedido: `5f051ba1-a977-4d23-8c62-ff7aa5820b58`. Versão: `bab6410f-2f05-4069-8f4c-6f0142631322`. Turno de chat: `e41d239aea184d0cbd8df010b56c5070`.

O pedido nasce exclusivamente em POST /documents; não há enqueue/inserção direta pelo roteiro. GET autenticado confirma pronto. O chat usa a CLI confiável training-chat com o mesmo UUID de dono e a versão recém-ingerida explícita, como na real-r3; não é uma prova do endpoint HTTP /chat. O texto solicita um flashcard em modo cobertura do documento inteiro. Langfuse desligado, prompts offline versionados, chaves do .env utilizadas sem impressão, reranker calibrado existente sem mudança. A comparação de fontes da versão não pôde passar: a falha de E2 impede geração, recuperação e citações.

Os tetos padrão permaneceram RLIMIT_DATA 4 GiB, RLIMIT_AS 16 GiB, CPU 300 s, FSIZE 20 MiB, prazo integral 600 s, document_timeout 300 s, 1000 páginas e arquivo de 20 MiB. Só o diretório temporário foi isolado para a prova. Tentativa do job=1, worker_execucoes=1, chat_execucoes=1, upload_execucoes=1; sem reenfileiramento/repetição. A telemetria model_calls_admitted=2 conta admissões de E2/E3 concorrentes e não demonstra duas tentativas do mesmo fornecedor; a falha observada é E2/503. Nenhum retry foi adicionado, nenhum parâmetro/modelo/prompt foi ajustado após a falha.

## Arquivos e pendência

Alterados: `.env.example`, `apps/worker/README.md`, `apps/worker/tests/test_worker_security_r4.py`. Novos: pytest-r9.txt, casos-intactos-r9.txt, validador-r9.txt, roteiro-real-r4.py, real-r4-execucao.txt, real-r4/ e este relatório. Sem alteração de produto, contracts, ingestion, Dockerfiles, frontmatter ou casos congelados.

R8-1 e R8-3 corrigidos e provados. O critério final WRK-ING-001 (chat com fontes da versão após o caminho atual API/worker) permanece bloqueado por indisponibilidade externa do Gemini; exige decisão da coordenação antes de qualquer nova prova. Não há defeito de autorização demonstrado: index_ack/decisão efetiva/ready estão presentes. Não há evidência nesta execução sobre crédito OpenRouter nem qualidade de geração ou recuperação.
