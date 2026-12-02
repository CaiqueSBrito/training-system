# Progresso

Entrada mais recente no topo. Cada entrada: data, o que foi feito, estado do validador, próximo passo e pendências com o humano.

## 2026-12-02 — arquivadas `2026-11-30-apps-worker-upload` e `2026-12-01-apps-web`

- G4 por delegação do humano (2026-12-01) já registrado em T-027, T-028, T-029, T-030, T-031 e T-037; todas `concluida`. Pastas movidas para `governanca/mudancas/arquivo/`.
- **Entregue — worker e upload**: contratos de documentos e migrações (T-027); `apps/worker` com Procrastinate no Postgres, parse em processo filho com limites, fencing por (job_id, attempt), bytes apagados ao terminar e reconciliação de pendentes sem job (T-028); `POST/GET /documents` com CSRF, 413 antes da leitura, 415 pelo conteúdo, 429 por usuário, prazo total do corpo (408) e vagas por dono (T-029).
- **Entregue — web**: `apps/web` (Next.js) com tipos gerados do OpenAPI e guarda no build, conta com CSRF e retorno pós-login saneado (T-030), documentos com polling e chat SSE com progresso, itens e fontes só como texto (T-031); `GET /auth/csrf` na API para recuperar o token após recarregar (T-037).
- **Specs vivas**: criadas `documentos` (9: DOC-ENV-001–003, DOC-LIM-001, DOC-EST-001, DOC-ARM-001, WRK-JOB-001, WRK-ING-001, WRK-REC-001) e `web` (7 WEB-*); `api` passa de 9 para 10 com AUT-CSR-002. Total 65 requisitos.
- **Evidências principais**: relatórios, provas focais e revisões entre provedores em `arquivo/2026-11-30-apps-worker-upload/evidencias/T-027..T-029/` (inclui `revisao-anthropic-final.md` e `reavaliacao-seguranca-llm-r6.md` do T-028) e `arquivo/2026-12-01-apps-web/evidencias/T-030,T-031,T-037/` (Vitest, Playwright contra a API real, revisões openai e `seguranca-llm`).
- **Pendências reais (ressalvas aceitas, reservadas para a revisão OWASP pós-deploy)**: N1/R7-1 — equidade de fila por dono no worker e embeddings repetidos em nova tentativa; I1/I2 da `seguranca-llm` R4 da T-028 (`revisao-seguranca-llm-r4.md`); B11 — CSP da web com `'unsafe-inline'`, sem nonce; limites da auditoria axe (cobre só o que a ferramenta detecta; WCAG manual não comprovado).
- Regressão: REG-028 a REG-034 acrescentados, todos com teste executável conferido no caminho.

## 2026-12-02 — loop autônomo mantido e revisão OWASP depois do deploy pronto

- Instrução literal do humano: "continue as implementações em loop, como anteriormente, de forma autônoma, após o deploy estar pronto, faça uma revisão de segurança com base na OWASP".
- Efeito: a delegação de 2026-12-01 continua valendo. Quando T-033 a T-035 estiverem concluídas, o orquestrador abre uma tarefa de revisão de segurança somente leitura cobrindo OWASP Top 10 (2025), OWASP ASVS 5.0 nível 2 e OWASP Top 10 para aplicações LLM (2025), executada por revisor que não construiu o código, com achados corrigidos pelos papéis donos antes do aceite final.
- Estado atualizado: implementação e revisões técnicas da web T-030/T-031 aprovadas, sem antecipar G4; T-032 concluída; T-033 em construção; T-034 corrigida por inspeção, prova operacional de CI bloqueada. T-028: contratos DOCX R6 aprovados por google e segurança; classificação de transporte Qdrant em andamento. T-037: código aprovado, dois erros de setup da revisão sem causa confirmada. T-017: diagnóstico offline C13 em revisão google; avaliações pagas continuam bloqueadas pelo limite da chave OpenRouter. T-038 revisada tecnicamente, dependente da comparação T-036.

## 2026-12-01 — consolidação da governança: quatro mudanças arquivadas, duas bloqueadas

- G4 registrado por delegação do humano (2026-12-01, frase literal na entrada seguinte), em cada tarefa, só onde a última evidência de todos os requisitos é Passou/Não se aplica com arquivo e há revisão de outro provedor aprovada; nenhum aceite atribuído ao humano para itens específicos.
- **Arquivadas** em `governanca/mudancas/arquivo/`: `2026-11-24-arquitetura-aplicacao` (T-009), `2026-11-24-infra-local-observabilidade` (T-002–T-004), `2026-11-24-ingestao` (T-005–T-008; T-006 e T-008 estavam em `provar` com provas e revisões posteriores) e `2026-11-26-apps-api-autenticacao` (T-023–T-026; evidência de RAG-SAI-001 da T-023 registrada a partir de `inspecao-adr-0018.md`).
- **Specs vivas**: criadas `aplicacao` (4 ARQ), `infra` (3 OBS-INF/CFG) e `api` (9 AUT/API); `ingestao` passa de 6 para 10 (ING-FMT-001, ING-CHK-002, ING-INJ-002, ING-LIN-001); `chat` mantém 22, com RAG-SAI-001 substituído pelo texto puro validado (decisão A4). Total 48 requisitos.
- **Concluídas sem arquivar a mudança**: T-019 e T-020 (`2026-11-24-pipeline-chat-rag`; na T-019, RAG-CLS-002, RAG-JUI-003 e OBS-TRC-001/002 passam a Não se aplica porque o executor registrou que pertencem à T-021, que os mantém); T-010–T-016 (`2026-11-24-correcao-integral-ressalvas`; na T-016, OBS-DIA-001 ganhou entrada Passou a partir da R2 da T-017, com a causa histórica r2/run3 mantida Bloqueado).
- **Estados corrigidos**: T-018 `revisar` → `bloqueada` (RAG-REC-002 Passou registrado a partir da reavaliação Anthropic e das provas `rec002-*`); T-021 `construir` → `bloqueada`; T-010 `provar` → `concluida`.
- **Bloqueios que mantêm as duas mudanças abertas** (ação que fecha cada um nas próprias tarefas):
  - T-017 / EVAL-INT-001 Falhou (HTTP 503 no controle `negative-10` da R2): executar uma vez, com o provedor disponível, só `packages/ingestion/tests/test_indexing.py::test_ING_INJ_001_each_r3_case_with_configured_real_judge`, como plano focal explícito.
  - T-018 / RAG-REC-001 Bloqueado: adaptador do RetrievalService (E5–E7) no `evals/runner_ressalvas.py` e uma execução do diff RAGAS contra a baseline `ragas-run-b647f4ac987c`.
  - T-021: OBS-TRC-001 Bloqueado (Langfuse desligado; exige um turno real com trace `chat_turn` lido no Langfuse), T-018 concluída e uma prova focal do snapshot final com evidência por requisito para os 15 requisitos ainda sem entrada e para RAG-REC-002 (última entrada Falhou).
  - T-022: RAG-JUI-003 Não executado (artefato real sem reparo); execução real com reparo no E10 e revisão OpenAI independente dos resultados reais; depende da T-021.
- Regressão: REG-015 recolocado na tabela; REG-016 a REG-027 acrescentados, todos com teste executável conferido no caminho.
- Validador: `uv run --no-sync validar-governanca` OK (9 mudanças, 31 tarefas, 48 requisitos). Sem commit.

## 2026-12-01 — delegação autônoma até a aplicação pronta para deploy

- Instrução literal do humano: "Continue a implementação em loop, ate ter uma aplicação pronta para deploy, caso precise tomar decisões, considere as regras de negócio busque na internet algo e resolva de forma autônoma".
- Efeito registrado: o orquestrador decide em nome do humano as questões técnicas e de produto necessárias (gates G1–G4, alterações de casos aprovados, escolhas de dependência e de hospedagem), sempre citando esta delegação no registro do gate, com a justificativa e a fonte consultada. Nenhum gate é registrado como se o humano tivesse decidido aquele item específico.
- Limites mantidos: regras duras do `AGENTS.md` (sem mock em produto, quem constrói não revisa, evidência com status exato, validador antes de commit, trailer `Refs`); nenhum segredo versionado; deploy efetivo em infraestrutura paga ou com credenciais fora do `.env` local fica preparado e documentado, não executado.
- Estado nesta data: mudança `2026-11-26-apps-api-autenticacao` revisada (T-023 a T-026); `2026-11-30-apps-worker-upload` com T-027 aprovada, T-028 implementada (`ee0cb1b`) com pendências de prova, T-029 a fazer.

## 2026-11-25 — pipeline de chat implementada e execução final real aprovada tecnicamente

- T-018 a T-020 entregues com revisões entre provedores distintos; T-021 integra E1–E12, CLI, rastreabilidade persistente, contexto canônico filtrado e um único reparo global. Autoria mista e revisão das correções registradas em `evidencias/T-021/reavaliacao-openai-r2.md`.
- Execução real única do snapshot final: `t021-real-22f305ef0d8849e4a5ffd4a38f86e6d2`, exit 0, status ok, um item, sete chamadas, commit confirmado por conexão separada. PG/Qdrant descartáveis em migração 0005; captura 0600. Manifesto `real-cli-r2/manifest.json` fixado em SHA-256 `68d0268b82f7dfe14116d7d9272e3f2579bee6a7ae6541ffea6d799d9f0d3fc3`.
- Focais preservam falhas e complementos; não há alegação de suíte integral verde nem reinterpretação da falha histórica T-017.
- T-022: F1–F6 e achados adicionais corrigidos; revisão independente da sessão OpenAI em `evidencias/T-022/revisao-independente-sessao-openai.md`. Parecer do agente do mesmo provedor permaneceu técnico, não foi tratado como independente.
- Avaliação real concluída: juiz técnico julgou 15/15 casos em 15 requisições, concordância 14/15 (93,33%), uma falsa aprovação em JUI-011 (trivialidade/R2), nenhuma falsa rejeição. Faithfulness do item final: 1,0, duas chamadas. Sem repetição para obter sucesso; a primeira configuração de calibração bloqueou antes da rede por PROMPT_SOURCE ausente. Não há alegação de qualidade geral a partir de um item nem de calibração humana.
- A falsa aprovação permanece evidência de limitação do juiz, sem alterar rubrica/modelo/limiar após resultados. Comparação antes/depois bloqueada pela ausência de protocolo no manifesto antigo. Produção continua não comprovada.
- Langfuse permanece desligado. Sandbox próprio removido após coleta: banco e container Qdrant descartáveis excluídos, arquivo de ambiente temporário sem resíduo, recursos compartilhados preservados; evidência `evidencias/T-021/real-cli-r2/cleanup.json`. Validador final passou: 6 mudanças, 22 tarefas, 28 requisitos. Sem commit/push/deploy nesta rodada. Autonomia contínua vigente; aceite humano não foi simulado.

## 2026-11-24 — implementação autônoma do caminho de chat E1–E12

- Pedido humano: "Continue a implementação da pipeline rag de forma autônoma"; autonomia contínua anterior vigente, sem novos pedidos de autorização. Mudança `2026-11-24-pipeline-chat-rag` registrada com escopo, interfaces, requisitos vivos e permissões literais.
- Três frentes independentes despachadas no mesmo checkout com propriedade separada: T-018 recuperação híbrida/cobertura/cross-encoder (GPT-6.1 Sol, `ctx_bdc63d216c9e`); T-019 agentes ADK, geração/juízes e validação (Anthropic Opus, `ctx_cc9dc1cd7150`, revisão OpenAI); T-020 persistência completa do chat, limites e continuação (GPT-6.1 Sol, `ctx_8af50d85ac08`).
- T-018 é o único dono do lock nesta onda; T-019 declara seu pacote e comunica quando pronto. Não resolver dependências nem rodar suites pesadas concorrentemente. Modelos da aplicação e chave de embedding preservados.
- T-021 integrará E1–E12 e CLI real após entrega das interfaces e provas focais; nenhuma resposta fake, stub ou API HTTP incompleta. Front-end/autenticação/deploy não fazem parte deste corte.
- Langfuse permanece desligado; prompts reais versionados offline devem registrar fonte/hash sem alegar publicação remota. Decisão aditiva necessária antes da integração, sem alterar ADR aceita.
- Bloqueios anteriores ficam preservados: a prova antiga não foi tornada verde e a causa histórica sem traceback permanece inconclusiva. Isso não impede implementar comportamento novo com evidência própria.

## 2026-11-24 — integração executada; bloqueios externos e históricos explícitos

- Correções T-010–T-016 implementadas e revisadas; matriz atual em `2026-11-24-correcao-integral-ressalvas/matriz.md`. Não há encerramento fictício das 16 ressalvas.
- Calibração real `ragas-calib-0fd37cd1aae7` e primeira baseline real `ragas-run-b647f4ac987c` passaram com dataset 1.0.1: precisão aproximadamente 1, recall 1, cobertura canônica 1. Escopo: ingestão/consulta segura, sem geração nem comparação histórica.
- Integrada local R1: 597 passaram, 6 falharam; fixtures corrigidas com provas focais. Integrada R2: **602 passaram, 1 falhou, 2 desmarcados**. Único bloqueio restante: Gemini HTTP 503 no controle negative-10, attempts=1, sem retry. Não se declara suíte verde.
- Ressalvas da revisão Anthropic sobre cobertura de TRUNCATE/head, exceção específica, preservação de fixtures, escopo e manifesto corrigidas; focal adicional passou em 7 casos. Complementos não são apresentados como terceira suíte completa.
- Manifesto, fontes/hashes, casos/versões, saídas e evidência por requisito em `evidencias/T-017/`. T-017 permanece bloqueada para conclusão integral por indisponibilidade do provedor. Nenhum limiar/modelo/prompt foi alterado para obter sucesso.
- Diagnóstico sanitizado futuro foi implementado; a causa da falha histórica sem traceback continua Bloqueado por decisão explícita do humano. HTTP 429 da R1 e HTTP 503 da R2 são observações novas, não causas atribuídas retroativamente.
- Langfuse segue desligado; sem commit, push, deploy ou exclusão de dados compartilhados. Autonomia continua vigente, sem solicitar confirmação para correções técnicas alcançáveis.
- Fechamento da revisão técnica: Anthropic R2 aprovou código de testes/documentação e confirmou os 62 hashes do manifesto; os achados 1–5 foram resolvidos, sem aprovar a suíte reprovada. Governança final passou (5 mudanças, 17 tarefas, 28 requisitos); serviços ativos observados: somente app-postgres e qdrant.
- Checklist: verificação integrada foi executada e registrada, mas seu gate não passou por HTTP 503 externo. A única investigação sem conclusão causal continua sendo a falha histórica sem traceback. Não há autorização técnica para inventar essa causa, repetir chamadas até passar ou arquivar a mudança como integralmente aprovada.

## 2026-11-24 — execução autônoma autorizada até ordem de parada

- Instrução literal do humano: "De agora em diante até eu falar que pare, você não precisa de minha autorização para nada, continue de forma autônoma".
- Autorização contínua comunicada ao run Orca (`msg_a9eee96626ab`); decisões e verificações necessárias seguem sem novos pedidos de confirmação. Registrar a fonte humana, sem simular respostas individuais nem converter resultados de teste em aprovação fictícia.
- Situação técnica: 14/16 itens corrigidos/provados no checklist; falta a verificação integrada. A determinação da causa histórica continua Bloqueado por evidência ausente, conforme decisão explícita anterior do humano.
- T-010–T-014 e proteções locais revisadas; corpus real: 9 ataques e 11 controles passaram com juiz Gemini real. Embeddings dessa focal são dublês restritos ao teste, não uma prova de embedding real.
- RAGAS instalado (0.4.4), dataset e limiares iniciais aprovados; humano declarou OpenRouter configurado e chave Gemini rotacionada. Runner em correção da revisão OpenAI R2; próxima etapa é revisão da correção, calibração real, primeira baseline se controles passarem e prova integrada.
- Não há comparação histórica RAGAS; primeira baseline limita-se à ingestão/consulta segura disponível, não geração. Langfuse permanece desligado. Nenhum push/deploy/exclusão de dados alheios é necessário para encerrar as ressalvas.

## 2026-11-24 — correção integral autorizada; execução T-010 iniciada

- Humano aprovou G1/G2 para T-010–T-017 (`aprovo_proposta_contratos_e_execucao_T010_T017`) e dispensou G3 dessas tarefas (`dispenso_G3_T010_T017`); testes continuam antes do produto, casos antigos permanecem intactos e G4 não foi aprovado.
- T-010 despachada para GPT-6.1 Sol/OpenAI (`ctx_45dbdb7a6e9e`), fallback do Opus sem créditos. Próximo: integrar contratos e paralelizar T-011/T-012; revisão independente Google.
- Casos canônicos propostos movidos sem alteração para a pasta `casos-propostos/` da mudança enquanto não implementados; coleta dos 189 testes existentes verificada sem erro. T-010 instalará os novos casos antes do produto.
- Backend (`ctx_3017e7ea9815`) reportou 50 testes de linhagem aprovados, mas a focal agregada falhou na guarda de logs. Complemento autorizado apenas offline/Qdrant para corrigir a guarda; não atribuir ainda aprovação integral.
- Incidente: executor reportou credencial exposta em traceback. Principal comunicou revogação/substituição da GEMINI_API_KEY ao humano e suspendeu novas chamadas reais até confirmação. Artefato sanitizado não remove exposição anterior. Registro sem segredos: `evidencias/incidente-credencial.md` da nova mudança.
- LSP Python indisponível no harness, inclusive com caminho absoluto; problema de detecção relatado via report_issue. T-010 usa inventário AST local documentando a limitação, sem instalar dependência nem alegar sucesso LSP.
- Validador anterior: OK (5 mudanças, 17 tarefas, 28 requisitos); nova execução fica para o fechamento da integração documental. RAGAS, chave OpenRouter, baseline e limiares permanecem pendentes.
- Atualização: revisão Google `ctx_d072ae09d0c3` aprovou os itens 1/2/15/16 (migrations, CHECKs/triggers, logging técnico e Qdrant/lotes) com provas locais 50 + 41 testes; corpus real continua bloqueado. T-010 passou com 261 testes e recebeu revisão Google aprovada (`ctx_e8ddb8fa3dab`), limitada a contratos/ADR-0015. T-011 (`ctx_34fd30a2a133`) e T-012 (`ctx_def9752fed18`) executam persistência e parse em paralelo; os contratos sozinhos não encerram proveniência/persistência/auditoria fim a fim.

## 2026-11-24 — proposta para eliminar integralmente as 16 ressalvas

- Preparado pacote `2026-11-24-correcao-integral-ressalvas`: proposta, delta (16 requisitos), design, contratos, ADR aditiva em rascunho, matriz 16/16, casos C01–C16 e plano de implantação em dados existentes; tarefas únicas T-010–T-017 propostas, ainda aguardando permissão específica.
- Ordem literal registrada: "corrija todas as ressalvas". G1 desta proposta e G3 de casos novos **pendentes**, sem herdar dispensa T-003–T-008. Próximo gate real: apresentar proposta/interfaces/casos ao humano; depois G2 por tarefa e G3 com hashes. Revisão independente do planejamento OpenAI deve ser Google (fallback autorizado de Opus sem créditos).
- Novo arquivo isolado `packages/contracts/tests/test_ressalvas_contratos.py`, não executado nem aprovado; depende do módulo real futuro `training_contracts.ingestao`, sem skip/fallback. Coleta pode falhar até implementação autorizada; casos antigos intactos. Nenhum produto/dependência/lock alterado por este worker, sem testes/build/lint.
- RAGAS **Bloqueado**: principal confirmou ausência de instalação, runner/evals, dataset, baseline/limiares e chave OpenRouter. Juiz não será trocado nem rubrica criada. Causa histórica da falha run3 **Bloqueado** por captura incompleta; plano instrumenta somente falhas futuras. Langfuse segue desligado.
- Inventário informado pelo principal (15 pontos no Qdrant, sem tabela de linhagem na app observada) não comprova órfão: exigir manifesto de propriedade/run, escopo/quiescência e autorização específica antes de remover fixture; nenhuma exclusão realizada/autorizada nesta entrega.
- Validador: resultado final registrado em `2026-11-24-correcao-integral-ressalvas/evidencias/validador.txt`. Desvio de procedimento: executado na retomada e novamente ao final, excedendo a ordem de somente uma execução final; não houve testes/build/lint.

## 2026-11-24 — fallback de provedores e continuidade

- Humano autorizou GPT-6.1 Sol como fallback do Opus 5.5; política em `papeis/README.md`, mantendo revisão por provedor efetivo distinto.
- Revisão rodada 2: T-006 e T-007 aprovadas com ressalvas; T-008 reprovada por falsos positivos da heurística e limpeza insuficiente do teste real no Qdrant. Correções continuam antes do G4.
- Langfuse pode ser desligado temporariamente por ordem do humano, sem remover volumes; Postgres da aplicação e Qdrant devem permanecer ativos.
- Verificação desta alteração: executar `uv run validar-governanca`; aceite final das mudanças de produto continua pendente.

## 2026-11-24 — mudança `2026-11-24-spec-contratos-chat` concluída e arquivada

- Spec viva criada: `governanca/specs/chat/spec.md` (22 requisitos) e `governanca/specs/ingestao/spec.md` (6).
- `packages/contracts` (T-001, papel `arquiteto`, construída por anthropic e revisada por google): modelos Pydantic e 19 JSON Schemas; 189 testes passam; RAG-CLS-001, RAG-PLN-001 e RAG-GEN-002 com evidência `Passou`. Revisão: reprovado → aprovado com ressalvas → aprovado. Aceite do humano (G4): "Aceito".
- Decisões do humano: intenções do E3 (G1), Bloom `compreender` (taxonomia revisada), E1 sem intenção nem modo.
- Três casos de regressão registrados (`regressao.md`, REG-001 a REG-003).
- Ambiente: Antigravity CLI oficial nativo em `~/.local/bin/agy` (o Snap comunitário não acessa `uv` nem o Orca).
- Vigilância: `_ItemBase` depende de `__pydantic_base_init__`; conferir ao atualizar o Pydantic.
- Validador: OK (1 mudança arquivada, 1 tarefa, 28 requisitos na spec viva).

Próximo passo: commit da fundação pelo humano (habilita worktrees isolados para os workers); depois, a próxima mudança de implementação (trilha LLM).

## 2026-11-24 — fundação

- Arquitetura da pipeline RAG aceita (`docs/arquitetura/pipeline-rag.md`) e ADRs 0001–0007 aceitas.
- Workspace uv (Python 3.13, carência de 7 dias) com `packages/llm` (litellm 1.109.1).
- Governança neutra criada: `AGENTS.md`, `CLAUDE.md`, `.omp/RULES.md`, `governanca/` (pipeline, papéis, instruções, modelos), skills em `.agents/skills/` e validador `uv run validar-governanca`.
- Sem specs vivas e sem mudanças abertas.

Próximo passo: primeira mudança (spec e contratos da pipeline de chat).

Pendências com o humano (arquitetura §11): banco da linhagem, parser de documentos, lista de intenções do E3, rubrica de viés/padrão do E10, calibração do juiz de saída, plataforma de CI.
