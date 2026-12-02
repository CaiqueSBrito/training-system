# Reavaliação OpenAI R3 — T-033

Data: 2026-12-02, observação final às 18:45 UTC. Executor google; revisor openai; dispatch `ctx_75adbcdd147f`. Commits: `6e8aede455122e35fe5179587971d131451a4783` e HEAD `393f536004ccb9e8b3eb1998c20325c1e3744527`.

**Veredito: N1/N2 resolvidos; T-033 ainda reprovada tecnicamente por R3-01 abaixo.** O novo estágio de modelos resolve dependências sem o lock e sem a política de carência. O CI de `6e8aede` também terminou com falha; não encontrei execução do HEAD. Este parecer não altera gates nem declara a jornada de produção comprovada.

## R3-01 — P2 — Estágios de modelos resolvem dependências fora da política do projeto

**Falhou.** `apps/api/Dockerfile:12-15` e `apps/worker/Dockerfile:13-19` executam `uv pip install` em estágios novos que não recebem `pyproject.toml`, `uv.lock` ou configuração equivalente. Não há `--exclude-newer`, `UV_EXCLUDE_NEWER` ou conjunto transitivo congelado com hashes. Fixar apenas huggingface-hub, ou torch/torchvision/docling/rapidocr, deixa as dependências transitivas abertas. A política `exclude-newer = "7 days"` da raiz não existe nesses estágios; o `uv sync --frozen` posterior pertence a outro estágio e não controla essa resolução.

A divergência é observável na própria prova: `build-worker-api-models-stage.txt:136,196-226` registra resolução/instalação de **108 pacotes**, incluindo `docling-core==2.109.0` e `huggingface-hub==2.5.0`. O lock do commit contém `docling-core==2.107.1` e `huggingface-hub==1.33.0`. Portanto o estágio que produz os modelos usa um conjunto diferente do runtime validado pelo workspace. O `--index-strategy unsafe-best-match` também pesquisa versões entre PyPI e o índice CPU para toda essa resolução; não reproduz o vínculo explícito só de torch/torchvision do workspace.

Isso reabre a garantia de controle de dependências/carência associada a R5 e à regra dura 4/ADR-0007, mesmo sendo ambiente de build: esses pacotes executam código para produzir os artefatos copiados ao runtime. Não afirmo que alguma versão concreta instalada tenha menos de sete dias ou seja maliciosa; o defeito demonstrado é a resolução sem a política exigida e fora do conjunto congelado.

Manter o estágio de cache separado, mas fornecer um conjunto dedicado de dependências autorizado, congelado com hashes e origem explícita, resolvido sob a carência; ou instalar um subconjunto derivado do lock com essas garantias. Provar que a instalação do estágio models usa esse conjunto e não uma resolução livre. Isso pode ser independente das alterações de código de `packages/` sem dispensar a política de dependências. Não reconstruí imagens nesta revisão.

## N1 e N2

| Achado | Status | Conferência |
| --- | --- | --- |
| N1 — base exige segredos Langfuse desligado | Passou | As expressões obrigatórias e o bloco de ambiente compartilhado migraram para `infra/compose.langfuse.yaml`; a base não as interpola. O caso novo remove variáveis herdadas `LANGFUSE_*`, usa segredos opcionais vazios e exige sucesso na base, além de recusar cada segredo vazio no overlay. Passou na focal 19/19 e novamente na R3. Sonda independente desta revisão, com ambiente sintético e todos os `LANGFUSE_*` ausentes, `docker compose -f infra/compose.prod.yaml --env-file /dev/null config -q`: exit 0, stderr vazio. |
| N2 — Redis não lê arquivo root 0600 | Passou | A base acrescenta CHOWN ao conjunto restrito de capabilities, executa `chmod 0600` antes de `chown redis:redis`, e só depois chama o entrypoint oficial que troca de usuário. O teste real sobe Redis com o overlay e prova saúde, PONG autenticado, NOAUTH sem senha, arquivo `redis:600` e senha ausente de `ps`. Passou na focal 19/19 e novamente na R3. A primeira tentativa malsucedida permanece no histórico; não é apresentada como sucesso. |

A alteração do caso congelado de M2 para incluir o overlay está autorizada no corpo da tarefa e documentada em `alteracao-caso-r2-n1.txt`; as asserções de recusa foram mantidas. `test_dep_r2_n1_n2.py` é regressão executável. A prova do Redis não demonstra que todo o perfil Langfuse fica saudável ou exporta traces.

## Worker e estágios de modelos

**Passou** para o defeito específico de import. `diagnostico-worker-otel.md` reproduz o erro original de ingestão e identifica `ModuleNotFoundError: opentelemetry` em `training_llm.retry.record_attempts`. `6e8aede` declara `opentelemetry-api>=1.45,<2` no pacote LLM; lock usa 1.45.2. A imagem worker também sincroniza `training-observability`. O teste novo verifica a dependência declarada; a focal da imagem importa os módulos e chama `record_attempts('embedding', 1)` sem rede e com raiz somente leitura. Isso fecha a causa exata observada; não comprova uma ingestão completa após o reparo.

O relatório de diagnóstico descreve uma imagem anterior ainda não reconstruída e timeout de 1200s. É histórico anterior ao complemento R3: `relatorio-r3.md` e `pytest-r3-final.txt` registram a imagem worker nova `sha256:89aa218995058f6351efcc28ee814dc35e15451aa13ef2ef0131b5ee2250ce02` e API `sha256:60334af0e796e54a56756973e6130eca287c54eac290f20300089a1b607f151c`. Não interpretar a referência à imagem antiga como o estado final.

Separar `models` de `builder` evita invalidar o download dos pesos por alteração de código; build registrado de API/worker terminou com exit 0 em 341s. Runtime mantém venv não editável, usuário 10001, somente artefatos necessários, flags offline e revisão fixa do reranker. OCR/layout/tableformer continuam habilitados no download do worker. A focal comprova reranker offline, imagens API/worker sem root e auditoria prevista, mas não parse PDF/Docling offline completo. R3-01 impede aprovar integralmente o novo modo de construção.

`pytest-r2-n1n2-r2.txt`: **19 passed**, 6s, exit 0. `pytest-r3-final.txt`: **9 passed**, 21,09s, exit 0; há sobreposição de casos entre as focais, portanto não são 28 casos distintos nem uma nova suíte integral. A separação do build foi feita operacionalmente antes da focal; os testes de imagem ainda chamam `compose build` e reaproveitam o cache. Validador independente na retomada: **Passou**, 10 mudanças, 39 tarefas e 65 requisitos vivos, consistente com `validador-r3.txt`.

## Restante dos achados e requisitos

Conferidos contra a R2 e o diff até HEAD; as provas antigas não foram reexecutadas pelo revisor.

| Itens | Status | Situação até R3 |
| --- | --- | --- |
| R1 — retenção | Passou | Cálculo portável e caso real de sete diários/quatro domingos preservados continuam presentes; prova R2 aplicável, script não mudou nesta rodada. |
| R2/M2 — defaults de segredos | Passou | Defaults conhecidos removidos; exigências só no overlay e correção Redis agora provada. Usar base + overlay conforme comando documentado; `--profile langfuse` sozinho não substitui o overlay. |
| R3/B8/B9 — restauração e volumes/tag | Passou | Mantida exclusão nominal dos três volumes, sem `down -v`, e validação da tag antes da derrubada. É fechamento por inspeção e provas focais anteriores; execução completa do wrapper com volumes do Caddy preservados permanece Não executado neste parecer. |
| R4 — apps no Langfuse | Passou | Overlay mantém rede observability, dependência de langfuse-web e variáveis específicas nas apps. Configuração resolvida provada; trace real lido no Langfuse e partida integral do perfil continuam Bloqueado por ausência dessa prova no conjunto revisado. |
| R5/B10 — pacotes de backup | Passou | curl/jq/age continuam fixados. A correção específica do APK permanece; garantia global de resolução foi reaberta por R3-01. Carência individual de todas as bases/pacotes permanece Bloqueado por evidência completa ausente, conforme parecer anterior. |
| M1 — cifra/integridade | Passou | Backup/restore cifrados, validação explícita de hashes por arquivo, manifesto e nomes de coleção preservados, com provas R2 anteriores. Cópia off-VM e restauração operacional completa continuam Bloqueado por dependerem da prova T-035 e destino/procedimento real; age não autentica a identidade do autor do backup apenas por usar chave pública. |
| M3/M4/M5 | Passou | Dockerignore recursivo e exclusões, Node atualizado por digest, logs com rotação e Uvicorn sem access log preservados; sem alegação de auditoria geral de CVEs ou retenção temporal por simples rotação de tamanho. |
| B1/B2/B3/B4 | Passou | Bloqueio OpenAPI na borda, limite de corpo web/idle, IP fixo fora do pool e rede edge interna/public só no Caddy preservados. Escrita global sem limite mantém a ressalva de clientes lentos. |
| B5/B6/B7/B12 | Passou | Restrições de capacidades/raiz somente leitura, Qdrant autenticado, papel backup somente leitura e recusa admin TCP/bancos padrão mantidos. Qdrant autenticado ponta a ponta na jornada não é inferido das sondas. Caddy continua root com capability limitada. |
| B11 — CSP unsafe-inline | Não executado | Adiado explicitamente para revisão OWASP pelo dono frontend; permanece pendente, sem aprovação ou encerramento nesta revisão. |

DEP-TOP/PRX/BD/SEG/BKP mantêm as provas focais e limitações anteriores; DEP-IMG-001 tem a focal funcional R3 Passou, mas seu processo de construção requer a correção R3-01. Limites de memória/init/sinais não mudaram: worker 5 GiB para pico histórico de RSS 2,66 GB, limite de dados do filho 4 GiB, API 4 GiB, grace periods 240/600s. A nova imagem de worker 4,61 GB em disco não é medida de RSS; confirmação de memória conjunta, drenagem sob carga e jornada restaurada pertencem à T-035.

Permanecem os pontos operacionais já explicitados na R2: leitura da chave privada montada por UID 70, restore pelo wrapper, snapshot bruto materializado no tmpfs de backup de 256 MiB, cópia off-VM e RTO. Nenhum desses ganha status Passou por uma focal de import ou de Redis.

## CI — consultas somente leitura, sem rerun

Consultados `gh run list --limit 7 --json ...`, `gh run list --commit <SHA HEAD> --json ...`, `gh run view 46938036213 --json status,conclusion,headSha,jobs,url,updatedAt` e logs do job falho.

### Commit 6e8aede

[Execução 46938036213](https://github.com/CaiqueSBrito/training-system/actions/runs/46938036213), evento push, criada `2026-12-02T18:17:30Z`, SHA exato `6e8aede455122e35fe5179587971d131451a4783`; completed/failure, atualizada `2026-12-02T18:43:18Z`. **Falhou**.

- Validador, web (lint/typecheck/Vitest/build) e os quatro builds de imagens: **Passou**. Isso fecha os defeitos anteriores de contexto web/import de observability nesse snapshot, sem provar o build do HEAD posterior.
- Testes Python principais: **Passou**, 1618 passed, 22 skipped, 43 warnings, 647,30s.
- Verificações estáticas de infra/CI: **Falhou**, 3 failed, 41 passed, 1 skipped, 14 deselected, 1 warning, 4,06s. Falharam as negativas de ausência de `QDRANT_API_KEY`, `API_ATTEMPT_KEY_SECRET`, `API_CSRF_SECRET`.
- Publicação GHCR: **Não executado**, job skipped por falha anterior.

Causa visível para as três negativas: o job configura essas três variáveis sintéticas no ambiente do processo, enquanto `test_compose_recusa_segredo_obrigatorio_ausente` só as retira do arquivo de ambiente gerado. `conftest.py::run_compose` chama subprocess sem limpar o ambiente herdado; Compose encontra o valor do processo e aceita a configuração. É falha de isolamento do teste, não evidência de que `${VAR:?}` do produto foi retirado. Corrigir explicitamente o ambiente do subprocesso nos casos negativos e executar a prova autorizada; não declarar o CI verde nem remover as asserções. Atribuição causal limitada a essas três falhas, baseada em código e logs, sem expor valores.

### HEAD 393f536

Duas consultas por SHA exato `393f536004ccb9e8b3eb1998c20325c1e3744527` retornaram `[]`, a última às `2026-12-02T18:45:12Z`. **Bloqueado** para atestar resultado: nenhuma execução localizada desse commit. Não inferir que passou pelo build local, nem afirmar motivo da ausência sem evidência; não disparei ou reexecutei CI.

## Escopo da revisão

Somente leitura de código, histórico, casos, evidências e CI; validador obrigatório e uma sonda de configuração sintética sem subir serviços. Nenhum build, suíte, download de modelo, migração, backup/restauração, commit, push ou rerun. Único arquivo escrito: este relatório. Alterações concorrentes em T-035 foram preservadas.

Encaminhamento: corrigir R3-01 preservando o estágio dedicado, resolver o isolamento dos três casos do CI pela T-034, obter CI do snapshot final e completar as provas operacionais pendentes. N1/N2 não precisam ser reabertos sem nova mudança que os afete.
