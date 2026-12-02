# Revisão anthropic final da T-028, antes do aceite

Revisor: anthropic (worker Orca `task_dbc92caac3a4`, dispatch `ctx_9b1845026f18`). Data: 2026-12-02. HEAD: `8af32d3`.
Escopo: revisão somente leitura da R9 (`d23db37`, `relatorio-r9.md`, `pytest-r9.txt`), da prova real `real-r6` (`8af32d3`, `real-r6-execucao.txt`, `real-r6/`), das evidências no frontmatter de `tarefas/T-028.md` e dos vereditos das revisões R1 a R9. Esta revisão não fez chamadas pagas, não rodou testes e não alterou nada além deste arquivo.

## Veredito

**Aprovado com ressalvas. Não resta achado bloqueante de produto em aberto.** A T-028 está apta ao G4 do humano, com uma condição de rastreabilidade a cumprir antes do aceite (C1, abaixo). A condição pede só que o orquestrador atualize as referências de evidência, sem mudar código.

## 1. R9

| Item | Evidência | Status |
| --- | --- | --- |
| R8-1: o prazo da R4 tem ramo inequívoco | Em `d23db37`, `test_worker_security_r4.py` passa a usar `pytest.raises(WallTimeExceeded if kind == 'wall' else ResourceRejected)`, com CPU 20 < prazo 25 e `sleep(30)`. Um kill por CPU agora falha o caso em vez de passar pela superclasse. Os outros ramos não mudaram. | Passou |
| R8-3: documentação da ordem | `apps/worker/README.md:66-68` e `.env.example:110-111` registram `WORKER_CPU_SECONDS < WORKER_WALL_SECONDS < LEASE_SECONDS (900 s)`, os padrões 300 < 600 < 900 e a recusa na partida. | Passou |
| Prova focal | `pytest-r9.txt`: 4 passed, 3 avisos de limpeza de `/tmp/pytest-of-*` de outra tarefa, exit 0. | Passou |
| Nota menor | Nos ramos `memory`, `cpu` e `file` o caso ainda aceita a superclasse, que inclui `WallTimeExceeded`. O risco é baixo porque o prazo é de 10 s e a alocação e a escrita são imediatas. O R7 cobre esses ramos com asserção exata. | Sem ação |

## 2. Prova real `real-r6`

Execução única sobre `6fb4910` (retry de provedor da T-039), com o roteiro `roteiro-real-r4.py` (sha256 `fdb4b0a2…d528`, igual ao da real-r5).

| Verificação | Evidência conferida | Status |
| --- | --- | --- |
| Envio pela API real | `manifest.json`: cadastro 201, login 200, **um** `POST /documents` 202 sobre HTTPS loopback com cookie Secure e CSRF reais. `upload.json` mostra o pedido `a87b8ec8…` em `pendente`, e o roteiro não enfileira direto. | Passou |
| Worker até `pronto` | `manifest.json` e `detail.json`: pedido `pronto`, `reason` null, versão `10e3e410…`. Job `succeeded` com `attempts: 1`, `requeues: 0`, `worker_spawn: true`, `worker_exit: 0`, `bytes_presentes: false` (DOC-ARM-001 no caminho real). Os limites padrão (4 GiB, 16 GiB, 300 s, 20 MiB, 600 s, 300 s, 1000 páginas, 20 MiB) estão no manifesto. | Passou |
| Autorização e índice do mesmo dono | `autorizacao.json`: um chunk, `allowed: true`, `revision == ack_revision == 2`, `phase: ready`. `escopo_mesmo_dono` traz só a versão ingerida. Um chunk e um ponto. | Passou |
| Chat ok com fonte da versão ingerida | `chat.stdout.txt` traz `status: ok`, um flashcard e `fontes[0]` com `document_id` igual ao pedido, `document_version_id` igual a `10e3e410…` e `chunk_id` igual ao de `autorizacao.json`. `chat-registros.json` mostra `user_id` igual ao dono sintético. O texto de `citacoes.json[0].evidence` é substring literal de `source.md`, verificado localmente. `consultas.json` traz as duas consultas reescritas. | Passou |
| Tentativas registradas | `chat-diagnostico.json` mostra `provider_attempts` E3=2, E2=2, E4=1, E8=1 (duas chamadas lógicas) e E10=1, com `model_calls_admitted: 6` e `errors: []`, igual a `real-r6-execucao.txt`. As repetições de E2/E3 são o retry da T-039, dentro do limite. Não houve retry manual (`repeticao_para_obter_sucesso: false`) e não houve 402 do OpenRouter. | Passou |
| Integridade dos artefatos | Recalculei os sha256 de todos os artefatos de `real-r6/` e das pastas `real-r4/` e `real-r5/` preservadas. Todos batem com `verificacao.json`, então as falhas 503 históricas continuam intactas. | Passou |
| Limpeza e sigilo | API parada; TLS, temporários, banco e Qdrant exclusivos removidos. `verificacao.json` registra que não há valor sensível do `.env` nos artefatos. | Passou, pelo artefato; não reverificado no ambiente |

**Limites desta prova, todos declarados pelo executor:** o chat foi pela CLI confiável `training-chat` com dono e versão explícitos, não pelo endpoint HTTP `/chat`. É um turno de um documento pequeno. A prova não afirma disponibilidade dos provedores nem qualidade de geração. Isso basta para o cenário 1 de WRK-ING-001 ("a versão aparece no escopo e as fontes apontam para ela"). O cenário 2 (reenvio sem duplicar) é coberto pelos casos congelados, não por esta prova.

**Observação de escopo:** `6fb4910` (T-039) mudou `apps/worker/src/training_worker/isolation.py:175`, passando `api_key` ao `QdrantClient`. A pasta é do rag-backend, e a mudança está fora dos diffs revisados nas rodadas da T-028. É uma linha, coberta por `packages/ingestion/tests/test_qdrant_key_b6.py` e exercitada pela `real-r6`. Nenhum `pytest` de `apps/worker` rodou depois dela (ver R-F2).

## 3. Requisitos e achados em aberto

### Frontmatter `evidencias`

| Requisito | Última linha | Leitura |
| --- | --- | --- |
| DOC-ARM-001 | Passou → `pytest.txt` | O arquivo tem **status global Falhou** (10 failed, 757 passed, R3). Nenhuma das 10 falhas é caso de DOC-ARM. A cobertura posterior está em `pytest-r5.txt` (297 passed), `pytest-r7.txt` (126 passed, inclui o congelado `test_worker_documentos.py`) e na `real-r6` (`bytes_presentes: false`). |
| WRK-JOB-001 | Passou → `pytest-focal-migracoes-r2.txt` | 8 passed, mas é anterior à R4, que editou a 0008 no lugar (`64e554a`). Depois disso a migração passou em `pytest-r4.txt` (`apps/worker packages/lineage packages/ingestion`, 432 passed). As 2 falhas desse arquivo são o preparo S2, corrigido em focal, e o C13, já corrigido em `17fd669`. Nenhuma é de migração. A semântica de tentativas mudou na R7 e foi provada em `pytest-r7.txt`. |
| WRK-ING-001 | Passou → `real-r6-execucao.txt` (método real) e `real-r3` | Confirmado acima. |
| WRK-REC-001 | Passou → `pytest.txt` | Mesmo problema de DOC-ARM-001: arquivo com status global Falhou. A reconciliação foi refeita na R4 (S2) e provada em `pytest-r4.txt`/`pytest-focal-r4-s2-r2.txt` e em `pytest-r5.txt`. |
| DOC-ENV-003 | Passou → `pytest.txt` | Mesmo problema. O DOCX foi reforçado na R5/R6 e provado em `pytest-r5.txt` e `pytest-contratos-r6.txt` (424 passed). |

Os cinco requisitos estão marcados **Passou**, e há prova executada que sustenta cada um no código atual ou perto dele. Mas três linhas apontam para um artefato cujo status global é Falhou, e uma aponta para uma prova anterior à última mudança da migração. Isso fere a regra de evidência com status exato (AGENTS.md, regra 5) e já tinha sido apontado na A5 da primeira revisão.

### Achados das revisões R1 a R9

| Origem | Achados bloqueantes | Situação |
| --- | --- | --- |
| anthropic R1 (`revisao-anthropic.md`) | A1 (nome longo vira falha transitória) | Corrigido (`reavaliacao-anthropic-r4.md:14`) |
| seguranca-llm R1 | S1 (parse sem limite), S2 (reconciliação travável) | Corrigidos (`revisao-seguranca-llm-r4.md:7,21`) |
| anthropic R4 | R4-1 (PDF recusado pelo orçamento), R4-2 (erro cru perdia o transitório) | Corrigidos (`reavaliacao-anthropic-r5.md:10`) |
| seguranca-llm R5 | N2-R5 (nome percent-encoded escapava do orçamento XML) | Corrigido nos contratos R6 (`reavaliacao-seguranca-llm-r6.md:3`, Passou) |
| anthropic R5 | R5-1 e R4-3 (não bloqueantes, pediam decisão) | R5-1 resolvido no transporte R6 (google aprovou). R4-3 resolvido pela Alternativa A na R7 |
| R7 e R8 (anthropic, seguranca-llm) | nenhum | R7-2 seg e R8-1/R8-3 resolvidos na R8/R9 |
| R9, `real-r4`/`real-r5` | WRK-ING-001 Bloqueado por Gemini 503 | Resolvido pela `real-r6`, depois do retry da T-039 |

**Não há bloqueante aberto.** Continuam abertas estas ressalvas não bloqueantes, todas já registradas:
- N1 e R7-1 da seguranca-llm (equidade por dono e embeddings repetidos nas retomadas), aceitas como residual para a revisão OWASP pós-deploy.
- R7-2 anthropic: a Docling ainda classifica como `falha_no_parse` → `arquivo_invalido` falhas ambientais, inclusive o próprio timeout de 300 s. Depende de autorizar `packages/ingestion`.
- R7-3 anthropic: os ramos de IPC inválido no supervisor não têm teste.
- R7-4 anthropic: `design.md:251,256` ainda fala em "processo filho do parse", e a tabela `design.md:130-145` não tem as linhas `WallTimeExceeded`/`ResourceRejected`. `design.md` não muda desde `88cf34b`.
- R8-4 anthropic: um prazo perto de 899 s passa na validação.
- WRK-ING-001 diz "sem alterar parse, chunking, verificação de injeção, embeddings nem indexação". A T-028 tocou `packages/ingestion` em três pontos autorizados: a classificação em `protocol.py`, os limites da Docling em `core.py` e o transporte do Qdrant. Os três estão registrados em `Decisões e conflitos` e não mudam o resultado do parse ou da indexação. Fica a nota para o aceite.

## Condição e recomendações para o G4

- **C1 (condição de rastreabilidade, antes do aceite):** atualizar `evidencias` no frontmatter para que DOC-ARM-001, WRK-REC-001 e DOC-ENV-003 deixem de citar só `pytest.txt` (status global Falhou) e citem a prova focal posterior que passou. O mesmo vale para WRK-JOB-001, que deve apontar uma prova posterior à edição da 0008. O ideal é uma nova suíte única de `apps/worker` com `packages/lineage` no HEAD, sem chamadas pagas, porque nenhuma rodou depois de `d23db37` e `6fb4910` (R-F2). Isso cabe ao orquestrador, e eu não editei nada.
- **R-F2 (recomendação):** a última execução ampla do worker é `pytest-r7.txt`, sobre `15a7641`. Depois dela vieram a R8 (`config.py`, 62 testes na revisão R8), a R9 (4 testes) e a linha de `api_key` da T-039, coberta pela `real-r6`. A suíte única do item C1 fecharia essa lacuna.
- **R-F3 (antes de arquivar):** atualizar `design.md` conforme a R7-4, para que o arquivamento leve a semântica real dos limites à spec viva.

## Status desta revisão

| Verificação | Status | Motivo |
| --- | --- | --- |
| Revisão estática da R9 | Passou | Seção 1 |
| Conferência da `real-r6` e dos hashes dos artefatos | Passou | Seção 2; hashes recalculados localmente |
| Última evidência dos cinco requisitos | Passou, com a condição C1 | Seção 3 |
| Achado bloqueante aberto nas revisões R1–R9 | Nenhum | Seção 3 |
| Testes ou suíte nesta revisão | Não executado | O despacho não pediu execução; recomendado em C1/R-F2 |
| Chamadas pagas | Não executado | Proibidas pelo despacho |
| Aceite G4 | Não se aplica | Só o humano aprova |
