# Reavaliação OpenAI R4 — T-033

Data: 2026-12-02. Commit revisado: `003855ab6655d761e0c383f02e24fd33311cb7c5`. Executor google; revisor openai; dispatch `ctx_1a64ddf6dbc1`.

**Veredito: correções da R4 aprovadas tecnicamente no escopo revisado. R3-01 e o isolamento das negativas estão resolvidos.** Não encontrei novo achado impeditivo nesses ajustes. O CI desse push ainda estava em execução na última consulta; a aprovação do código não equivale a CI integral verde, aceite G4 ou aprovação de deploy.

## R3-01 — dependências dos estágios de modelos

**Passou.** API e worker agora copiam seus respectivos `models-requirements.txt` e instalam com `uv pip install --require-hashes --no-deps -r`. Não há resolução aberta de dependências transitivas: todas as entradas têm versões exatas e hashes; dependências adicionais não são buscadas automaticamente. Os builders do código mantêm `uv sync --frozen`.

Verificação independente, somente leitura, nesta revisão:

1. Executei os dois comandos `uv export --frozen --no-dev --no-emit-project --no-emit-workspace --no-header ... --format requirements.txt` com as receitas registradas em `infra/tests/test_dep_r4_models_lock_e_isolamento.py`, capturando stdout em memória. Ambos coincidem **byte a byte** com os arquivos versionados.
2. Li `uv.lock` com TOML e conferi cada tripla nome/versão/hash das duas exportações contra seus artefatos. API: **19 entradas, 79 hashes**; worker: **107 entradas, 533 hashes**. **Zero hash fora do lock e zero entrada sem hash**. As contagens incluem entradas condicionais por plataforma; não são contagens de pacotes efetivamente instalados no Linux.
3. O lock mantém `exclude-newer-span = P7D`; os artefatos datados mais recentes dessas exportações são de **2026-11-17**, anteriores ao corte de sete dias para esta prova de 2026-12-02. As diferenças concretas apontadas na R3 deixam de vir de uma resolução livre: as versões do estágio models agora são as exportadas do mesmo lock do runtime.

O worker ainda usa `unsafe-first-match` com índice CPU/PyPI. Neste contexto, versões e hashes obrigatórios limitam o conteúdo aceitável aos artefatos já congelados; procurar em outro índice não autoriza código com hash diferente. Isso fecha o achado anterior sem exigir que o estágio copie o checkout ou invalide o cache dos modelos a cada mudança de produto. Não significa que dependências não listadas serão automaticamente diagnosticadas pelo instalador: `--no-deps` não valida a completude transitiva; a prova de build/import é necessária e foi registrada pelo executor.

As exportações incorporam a política aplicada na resolução do lock; não é necessário refazer resolução com carência durante cada instalação congelada. Uma futura atualização deve regenerar os arquivos a partir do lock autorizado, mantendo os testes de igualdade. As ressalvas anteriores sobre reprodução integral dos pacotes apt/bases não são encerradas por esse ajuste de dependências Python.

## Isolamento das negativas do CI

**Passou.** `infra/tests/conftest.py::run_compose` agora fornece um `env` explícito ao subprocesso, removendo as chaves gerenciadas por `sample_prod_env`, `REQUIRED_SECRETS` e todas as `LANGFUSE_*`. Assim, as negativas avaliam a ausência no arquivo sintético sem valores concorrentes herdados do shell/CI. Isso altera o ambiente dos testes, não a precedência de ambiente da aplicação em produção.

A mudança congelada está autorizada no corpo da T-033 e registrada em `alteracao-caso-r4-env.txt`, com diff e hash `4a4a44c2e6fe0dd7b7165130d974b0a22708407af6f8926d0ddd882417151d72`. As asserções de falha, nome da variável e ausência de valor secreto não foram removidas.

Os três novos casos usam `monkeypatch.setenv` para inserir valor sintético em `QDRANT_API_KEY`, `API_ATTEMPT_KEY_SECRET` e `API_CSRF_SECRET`, omitem a variável do arquivo e exigem recusa sem vazamento do valor herdado. Os três passaram em `pytest-r4-final.txt`, junto às 13 verificações existentes de DEP-SEG-001. O job Python do CI de `003855a` também terminou com `conclusion=success`; seus logs ainda não estavam disponíveis pela consulta `gh run view --job ... --log` porque a execução global continuava aberta, portanto não atribuo contagens remotas sem vê-las.

## Ajustes adicionais do mesmo commit

| Ajuste | Status | Conferência e limite |
| --- | --- | --- |
| N-B1 — senha do migrador fora de argv | Passou | `restaurar-host.sh` exporta PGPASSWORD, passa `-e PGPASSWORD` sem valor e a remove após o comando e em trap. O valor deixa de constar do argumento de `docker compose`. Continua sendo segredo no ambiente do processo/contêiner, conforme o desenho autorizado. Caso estático passou; não executei restauração pelo wrapper. |
| N-B2 — não ignorar falha de remoção | Passou | Saiu `docker volume rm ... || true`. Para volume existente, erro do rm encerra o script sob `set -e`; há inspeção posterior e recusa se persistir. Só os três nomes de dados são percorridos, preservando Caddy/Langfuse. O caso novo é estático e não injeta uma falha real de Docker; não apresentar isso como ensaio destrutivo executado pelo revisor. |
| Coleção real com `@` | Passou | Backup/restore aceitam `gemini-embedding-2@3072@fmt-v1`, validam cada linha sem word-splitting, recusam nomes vazios/traversal/barra/controles e usam `jq @uri` nas URLs. Os caminhos locais mantêm o nome validado literal. Negativos adicionais e o backup/restore real com essa coleção passam na focal. Não houve relaxamento para `../x`, `a/b` ou espaços. |
| Alteração do caso backup | Passou | `alteracao-caso-r4-bkp.txt` registra a troca da coleção de prova pela chave real de embedding; hash `5971b85cedae18ee627b41428fba98c1c081cff61b6673e12f304146ee406fc3`, autorizado na tarefa. Mantidas verificações de cifra, modos, dados restaurados e privilégios. |

A revisão de segurança R4 existente também conclui Passou para N-M1/N-B1/N-B2 e validação da coleção. Este parecer chega à conclusão pela leitura própria do diff e das provas; não trata a conclusão de outro modelo como gate humano.

## Evidências e requisitos preservados

`relatorio-r4.md` e os logs preservam duas tentativas de build malsucedidas: DNS de pypdfium2 e timeout de regex. O build final de API/worker/backup registra exit 0 em 1089s; não transformo esse histórico em uma única tentativa sem falhas.

`pytest-r4-final.txt`: **34 passed in 43.50s**, exit 0. Inclui exportações/hashes, isolamento com ambiente herdado, segurança de configuração, N1/N2, import de opentelemetry no worker, backup/restore cifrado com coleção real, imagens API/worker não root e reranker offline. É uma focal, não uma suíte integral nova de todos os requisitos. Os builds, testes de imagem e operações descartáveis são provas do executor; não os reexecutei.

A validação inicial independente desta revisão: **Passou**, `governança OK: 10 mudança(s), 39 tarefa(s), 65 requisito(s) na spec viva`. `validador-r4.txt` preserva a falha anterior por hashes ainda não atualizados pelo coordenador; o estado atual verde não apaga essa ocorrência.

N1/N2 e o import de opentelemetry seguem fechados pelas focais R3/R4. R1–R5 e M1–M5/B1–B10/B12 mantêm os fechamentos específicos dos pareceres anteriores, agora com R3-01 corrigido. Não reexecutei as provas antigas de proxy, grants ou retenção. B11 (CSP unsafe-inline) permanece explicitamente adiado para o papel frontend/revisão OWASP, sem ser declarado corrigido.

Esta revisão não avalia a nova entrega operacional T-035 que chegou durante a sessão. Logo não concede aprovação à jornada restaurada completa, RTO, cópia off-VM, leitura de chave pelo UID 70, comportamento para snapshots maiores que o tmpfs de backup ou exportação real no Langfuse. Esses itens devem ser avaliados nas respectivas evidências operacionais; não inferir ausência atual de prova a partir do conjunto focal da T-033.

## CI deste push — sem rerun

Consultas: `gh run list` com inventário recente, identificação pelo SHA completo, e `gh run view 46953107557 --json status,conclusion,headSha,url,updatedAt,jobs`. A consulta inicial pelo hash abreviado retornou `[]`; o inventário por SHA completo identificou a execução, sem inferir ausência de CI pelo resultado abreviado.

[CI 46953107557](https://github.com/CaiqueSBrito/training-system/actions/runs/46953107557), evento push, SHA **003855ab6655d761e0c383f02e24fd33311cb7c5**, criado `2026-12-02T19:32:39Z`.

Última observação: **2026-12-02T19:44:53Z**, `status=in_progress`, `conclusion=""`:

| Job | Status |
| --- | --- |
| Validador de governança | Passou |
| Testes Python (Postgres 17 + Qdrant) | Passou |
| Web (lint, typecheck, testes e build) | Passou |
| Build web | Passou |
| Build worker | Passou |
| Build backup | Passou |
| Build API | Não executado — conclusão ainda pendente; job em execução |

**Bloqueado** para declarar resultado global do CI/publicação: build API ainda não concluído. O `updatedAt` global retornado continua `2026-12-02T19:32:47Z`, embora os jobs já tenham avançado; a tabela registra o estado dos jobs retornado na consulta. A consulta de logs do job Python respondeu que os logs estariam disponíveis quando a execução terminasse. Nenhum rerun, cancelamento, push ou disparo efetuado. O coordenador deve consultar o desfecho da **mesma execução**, sem trocar este registro por resultado de outro SHA.

## Escopo efetivo

Único arquivo escrito: este relatório. Leituras de código, tarefas, provas e GitHub; validador obrigatório; exportações congeladas para memória e comparação de hashes/metadados do lock. Nenhum build, instalação de dependência, suíte, backup/restauração ou alteração em serviço/volume. O HEAD avançou concorrentemente para `129fd6b` com documentação de T-035; o alvo desta revisão continua sendo o produto de `003855a`, e os arquivos concorrentes foram preservados.
