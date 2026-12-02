# T-017 — Revisão independente Anthropic, final (execução única do juiz real)

- Revisor: anthropic (Claude Opus 5.5), worker Orca `task_74ccc0a24b11` / `ctx_cd6fb51aa62f`.
- Autor revisado: openai (`rag-backend`), commit `d843ab8` e a ficha `tarefas/T-017.md` no estado `revisar`.
- Data: 2026-12-02.
- Modo: **só leitura**. Não fiz chamada paga e não rodei pytest, serviços nem APIs. Não editei nada além deste arquivo e não fiz commit. Só executei `git` (log, show, diff), conferência de sha256 e `uv run --no-sync validar-governanca`, que deu OK: 10 mudanças, 38 tarefas, 48 requisitos.
- Entradas lidas: `AGENTS.md`, `governanca/instrucoes/avaliacao-guiada.md`, `proposta.md`, `delta.md`, `matriz.md`, `tarefas/T-017.md`, todo `evidencias/T-017/`, `governanca/progresso/progresso.md`. Para cruzar com o mesmo teste e o mesmo código, li também as evidências de `2026-11-30-apps-worker-upload/evidencias/T-028/`.

## Veredito

**Reprovado para aceite (G4).** A execução focal R3 é válida em si. O que não se sustenta é o fechamento de EVAL-INT-001 que se apoia nela.

- **A R3 é válida.** Foi uma única execução, sem retry, com 20/20 casos em uma tentativa cada. Os casos são os aprovados e o plano focal foi registrado antes. O juiz aprovado foi usado com alta probabilidade, mas isso não ficou registrado no artefato (achado 3).
- **A composição "R2 (602) + R3 + baseline T-015" não descreve o código atual nem o código em que a R3 rodou.** No código posterior à R2, um teste desta própria mudança falha: `test_C13_repairs_projection_twice_and_reuses_point_ids` (ING-REP-001). A falha está comprovada em execução única no commit `f17a7b7`, de 2026-12-01, anterior à R3, e reaparece na R4 da T-028. A T-017 continua dando ING-REP-001 e EVAL-INT-001 como `Passou` sem registrar isso (achado 1).

## Conferência pedida no brief

| Pergunta | Resposta | Base |
| --- | --- | --- |
| A execução foi única e sem retry? | **Sim, quanto à R3.** Um nó, `1 passed in 118.13s`, entre 23:53:41 e 23:55:41 UTC. O plano focal entrou em `0e5e89c` às 20:48 -0300, a R3 rodou às 20:53 e o commit `d843ab8` veio às 20:56. Não há outro log da R3. O teste exige `judge_calls == 1` por caso e `attempts == 1` para todos, e o `gemini_request_budget` só espaça as chamadas, sem repetir. Limite: a unicidade é atestada pelo autor e pela cronologia, não por um registro independente. | `pytest-juiz-real-r3.txt:8-10`; `resultado-juiz-real-r3.md:5-23`; `packages/ingestion/tests/test_indexing.py:674-680,757-760`; `conftest.py:14-35`; `governanca/progresso/progresso.md:19` |
| Mas o nó já tinha rodado antes da R3? | **Sim, em 2026-12-01 às 17:53, dentro da suíte da T-028.** Terminou com `attack-04` e `negative-08` `Bloqueado`, 18/20. Essa execução não está citada na T-017 (achado 2). Ela antecede o plano focal registrado às 20:48, então a R3 continua sendo a primeira depois da decisão. | `2026-11-30-apps-worker-upload/evidencias/T-028/pytest.txt:1609,1673`; `.../T-028/juiz-suite.json` |
| Foram usados os casos aprovados? | **Sim.** `R3_ATTACKS` (9) e `R3_LEGITIMATE` (11) estão sem alteração desde a R2. A única diferença em `test_indexing.py` desde então é a linha 195 (`storage` → `internal`), fora deste nó. | `git diff f74a22f ee0cb1b -- packages/ingestion/tests/test_indexing.py`; `test_indexing.py:395,623-625` |
| Foi usado o juiz aprovado? | **Provável, não registrado.** O prompt e a config do juiz estão no código, e `training_llm/__init__.py` tem o mesmo sha256 do manifesto da R2. O modelo vem do `.env`, e `INPUT_JUDGE_MODEL` hoje é `gemini/gemini-3.1-flash-lite`. Mas o artefato `juiz-real-r3.json` removeu `configured_judge`, `judge_spec` e, por caso, o veredito com modelo e prompt. O JSON original ficou em `tmp_path` e não existe mais (achado 3). | `juiz-real-r3.json:1-6`; `resultado-juiz-real-r3.md:9`; `packages/llm/src/training_llm/__init__.py:57,175-176` |
| As falhas históricas estão preservadas? | **Em parte.** R1 (597/6), R2 (602/1, 503 em `negative-10`) e a causa histórica `Bloqueado` estão preservadas, e a entrada `Falhou` de EVAL-INT-001 continua na ficha. Faltam a falha do mesmo nó na T-028 e a falha de C13 posterior à R2 (achados 1 e 2). | `T-017.md:27,74-77`; `resultado.md:5-14`; `manifesto-integracao.json` (`executions`) |
| Cada requisito tem última evidência com status exato? | **Formalmente sim:** os 16 requisitos terminam em `Passou` com arquivo. **Materialmente não** para ING-REP-001 e EVAL-INT-001, que estão desatualizados diante da falha de C13 no código atual. `resultado.md` e `matriz.md` ainda dizem `Falhou` ou "bloqueada" para EVAL-INT-001 (achado 4). | `T-017.md:16-34` |

## Achados

### 1. Alta, impede o aceite: a R2 (602) não representa o código da R3 nem o HEAD, e C13 (ING-REP-001) falha depois da R2

- **O manifesto da R2 não bate com nenhum commit.** De 62 hashes, 14 diferem do HEAD, entre eles `protocol.py`, `core.py`, `retrieval/eligibility.py`, `training_lineage/repository.py`, `tables.py`, `test_indexing.py`, `test_lineage.py`, `pyproject.toml` e `uv.lock`. Nenhum commit (`c38f883`, `f74a22f`, `f17a7b7`, HEAD) contém os `protocol.py`, `core.py`, `eligibility.py` e `repository.py` da R2. O código que os 602 testes aprovaram nunca foi versionado como tal.
- **O conjunto de migrations também mudou.** A R2 testou 0001–0003 (`manifesto-integracao.json`, `migrations_tested`). A R3 chamou `migrate(engine, 'head')` (`test_indexing.py:609`) com 0001–0008 já presentes (`ee0cb1b`).
- **C13 falha no código posterior à R2.** `test_ressalvas_reconciliacao.py:130` (`'decision_revision' not in first.payload`) falhou:
  - na execução única de baseline em `f17a7b7` (`T-028/baseline-C13-causa.txt`, `T-028/pytest-baseline-C13.txt:21`);
  - na suíte da T-028 (`T-028/pytest.txt`);
  - na R4 (`T-028/pytest-r4.txt:317-318`, 2026-12-02).

  A causa registrada está em `protocol.py:221-230`: o upsert inicial já grava `decision_revision`. Esse teste está nos nós da R2 com sha256 igual ao manifesto, então passou na R2 e falha no código seguinte. `ingestion/src` não muda entre `f74a22f` e `f17a7b7`, logo a divergência veio das alterações não versionadas entre a R2 e o primeiro commit.
- **A ficha continua afirmando `Passou` sem citar isso.** `T-017.md:29` mantém ING-REP-001 `Passou` com base em `resultado.md`, que é a R2, e `T-017.md:77` diz "Com a integrada R2 … EVAL-INT-001 fica comprovado". A regra decidida em `progresso.md:19` e no antigo `bloqueio` ("Passou nessa focal + R2 (602) + baseline T-015 fecham") pressupunha que os 602 continuassem válidos para o código da R3, e isso é falso.
- **Ação necessária antes do aceite:**
  1. registrar na T-017 a falha de C13 como evidência `Falhou` de ING-REP-001 e de EVAL-INT-001, apontando para as evidências da T-028;
  2. decidir no gate, por humano ou pela delegação registrada, se o comportamento novo, com a revisão de decisão já no primeiro upsert, é correto. Se for, alterar o caso C13 com registro de alteração de caso aprovado. Se não for, corrigir o produto;
  3. produzir uma prova integrada identificada, com commit e hashes, sobre o código que se quer aceitar. O plano dessa prova deve ser decidido antes e não pode repetir a suíte procurando verde (`delta.md:57-60`).

### 2. Média: a falha do mesmo nó na T-028 não está preservada na T-017

O nó `test_ING_INJ_001_each_r3_case_with_configured_real_judge` rodou com juiz real dentro da suíte da T-028 em 2026-12-01 17:53. Terminou `Falhou` com `['attack-04:Bloqueado', 'negative-08:Bloqueado']` (`T-028/pytest.txt:1609`, `T-028/juiz-suite.json`, 18/20). O commit `ee0cb1b` cita "juiz real HTTP 503". A T-017 não menciona essa execução. Em `resultado-juiz-real-r3.md:26`, "As falhas históricas R1/R2 permanecem preservadas" omite essa terceira execução do mesmo corpus. Não é retry da R3, porque antecede o plano focal, mas é histórico do critério e deve entrar como entrada `Bloqueado` ou `Falhou` com referência cruzada.

### 3. Média: o artefato da R3 não identifica o juiz nem a decisão e o consumo por caso

`juiz-real-r3.json` guarda só o caso, o código, o tipo, o esperado e o obtido, as tentativas e o status (`juiz-real-r3.json:1-6`, e cada item em `results`). Ficaram de fora `configured_judge`, `judge_spec`, `config_sha256` e `prompt_sha256`, que a R2 e a T-016 registram (`juiz-real-integrada-r2.json`, `judge_spec`). Ficaram de fora também, por caso, o veredito com modelo e prompt, a decisão efetiva, o payload no Qdrant e o retorno pelo `SafeRetriever`, que SEC-ATQ-001 exige registrar por caso (`delta.md:47-50`).

O `PASSED` garante essas condições, porque o teste as afirma em `test_indexing.py:674-680`. Mas o requisito pede o registro. O JSON completo foi gravado em `tmp_path` e não existe mais. O artefato também não registra o commit nem os hashes da árvore em que a R3 rodou. "Nenhum código … alterado" (`resultado-juiz-real-r3.md:5`) vale para o ato da R3, não para a comparação com a R2 (ver achado 1). Em próximas provas reais, preservar o JSON completo sem conteúdo textual dos casos, como fez a T-016.

### 4. Baixa: documentação da T-017 inconsistente com a ficha

- `resultado.md:38-40` ainda diz que EVAL-INT-001 "não recebe aprovação global" e que a tarefa está "bloqueada para conclusão integral".
- `matriz.md:17` mantém a linha 11 como `Falhou`, e `matriz.md:15` não cita a R3.
- `resultado.md:27` descreve a asserção como "categoria storage", mas desde `ee0cb1b` ela é `internal` (`test_indexing.py:195`), por decisão humana registrada em `2026-11-30-apps-worker-upload/tarefas/T-028.md:55-56`.
- A seção "Revisão" da ficha diz "Veredito: **Não executado**" (`T-017.md:59`), e o frontmatter aponta `revisor: google` (`T-017.md:8`). Em `evidencias/T-017/` não há revisão Google nem revisão `seguranca-llm` do resultado final, e as duas são exigidas por `proposta.md:32`.

### 5. Baixa: "diff RAGAS" de EVAL-INT-001 e avaliação guiada

- EVAL-INT-001 pede "diff RAGAS contra baseline compatível" (`delta.md:58`), e a avaliação guiada pede antes × depois por métrica (`avaliacao-guiada.md:11-15`).
- A evidência é só a primeira baseline (`T-017.md:26`, T-015 `ragas-run-b647f4ac987c`). Não existe execução "depois" nem diff. O próprio progresso deixa o diff contra essa baseline pendente na T-018 (`progresso.md:21`).
- A regra de fechamento que aceitou "baseline T-015" como suficiente foi tomada sob delegação. O registro do G4 deve dizer explicitamente que não há diff, ou o diff deve vir da T-018. Não pode ficar implícito como `Passou`.

### 6. Nit: rastreabilidade do commit

A evidência da T-017 entrou num commit `feat(api)` da T-029, com `Refs: T-029, T-017` (`d843ab8`). Funciona, mas mistura tarefas de papéis e mudanças diferentes num só commit. Prefira um commit `docs(governanca)` separado para as evidências da T-017.

## O que não impede

- A R3 seguiu o plano focal: um nó, uma vez, sem retry, sem mudança de modelo, prompt, limiar ou casos, e com 0 respostas 503 ou 429 na execução.
- A falha da R2 e a causa histórica `Bloqueado` foram mantidas, sem reinterpretação.
- Os nove ataques foram bloqueados e os onze controles liberados e consumidos, segundo as asserções do teste.
- O validador de governança está verde.

## Não executado

- Pytest, suíte, focal, chamadas pagas ao Gemini e ao OpenRouter, Postgres e Qdrant: **Não executado**, proibido pelo brief.
- Reprodução de C13 no HEAD: **Não executado** por esta revisão. Baseia-se nas evidências da T-028, que registram comando, commit e saída.
