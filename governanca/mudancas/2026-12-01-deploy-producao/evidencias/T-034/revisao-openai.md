# Revisão independente OpenAI — T-034

Data: 2026-12-02. Autor declarado: google; revisor: openai. Commit revisado: `0db392a0f9ea9420d812f24c22133b59882aa913`. **Veredito: reprovada. DEP-CI-001: Falhou.**

Escopo: AGENTS.md, pipeline, delta, design, tarefa, todas as evidências da T-034, workflow e consumidores dos seus comandos. O workflow local coincide com o commit (`git diff 0db392a -- .github/workflows/ci.yml` vazio); SHA-256 `ce3dd88547d4b4ea276d2c5edc94306f3cf21c760db8efdaa7da81bd280969b1`. Checkout compartilhado com alterações de outras tarefas e commits concorrentes; nenhuma delas foi editada. Único arquivo escrito nesta revisão: este relatório. Sem commit, push, publicação ou alteração de casos.

## Achados

### F1 — P1 — Job web não instala uv/Python necessários aos testes e ao prebuild

`.github/workflows/ci.yml:114–138`: o job configura só Node.js. `apps/web/tests/openapi-tipos.test.ts:39` chama `uv run --package training-api python ...`; `npm run build` também dispara `scripts/check-openapi.mjs`, que chama uv. Jobs são isolados: instalar uv nos jobs Python/governança não o disponibiliza no job web.

**Falhou**, confirmado na [execução real do job web](https://github.com/CaiqueSBrito/training-system/actions/runs/46813316184/job/143228689100), commit exato revisado: `spawnSync uv ENOENT`, 1 teste falhou e 39 passaram; o build foi pulado. Não é ausência dos Dockerfiles da T-033. Preparar uv, Python da `.python-version` e dependências Python congeladas também neste job antes dos consumidores, usando actions já aprovadas, sem retirar a conferência real do OpenAPI. Acrescentar cobertura de regressão pelo fluxo de governança antes de declarar DEP-CI-001 atendido.

### F2 — P2 — Filtros de branches reduzem a cobertura exigida pelo delta

`.github/workflows/ci.yml:3–9`: push só dispara para `main`; PR só dispara quando o destino é `main`. DEP-CI-001 exige “A cada push e pull request”. Um push numa branch de trabalho sem PR não executa nenhuma verificação. **Falhou** por inspeção estática. Os casos G3 explicitamente testam eventos para main e os 11 passam, mas isso não cobre a redação mais ampla do delta, que tem autoridade superior. Ampliar os eventos mantendo o gate de publicação exclusivamente em push/main, ou obter decisão do orquestrador por delegação e alinhar formalmente requisito/casos; esta revisão não altera requisito nem casos aprovados.

## SHAs e carência das actions

**Passou**. Consulta efetiva pela API REST do GitHub com `gh api`, para cada repositório: `repos/{repo}/git/ref/tags/{tag}`, `repos/{repo}/commits/{sha}` e `repos/{repo}/releases/tags/{tag}`. Todos os refs retornaram `object.type=commit` e `object.sha` igual ao SHA do workflow; são tags leves, não objetos Git de tag anotada. “Tag” abaixo é a versão indicada no comentário do YAML. As datas são `published_at` da release, não apenas datas de commit. Todas são anteriores a 2026-11-25 e satisfazem sete dias em 2026-12-02.

| Action / versão | SHA confirmado | Publicação UTC |
| --- | --- | --- |
| [actions/checkout v7.0.1](https://api.github.com/repos/actions/checkout/git/ref/tags/v7.0.1) | `3d3c42e5aac5ba805825da76410c181273ba90b1` | 2026-07-20T15:10:05Z |
| [astral-sh/setup-uv v10.4.0](https://api.github.com/repos/astral-sh/setup-uv/git/ref/tags/v10.4.0) | `1db35dd8eee11c5894872e0b383ae6c406cf738d` | 2026-11-20T14:06:19Z |
| [actions/setup-python v7.1.0](https://api.github.com/repos/actions/setup-python/git/ref/tags/v7.1.0) | `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0` | 2026-10-22T02:56:04Z |
| [actions/setup-node v7.1.0](https://api.github.com/repos/actions/setup-node/git/ref/tags/v7.1.0) | `949feb2413d6458794dcd2491c4babbbce0c15c1` | 2026-10-08T02:52:34Z |
| [docker/setup-buildx-action v4.4.1](https://api.github.com/repos/docker/setup-buildx-action/git/ref/tags/v4.4.1) | `f87e5991a6d7451dcb8d9637bfbc97413f497069` | 2026-09-16T07:50:21Z |
| [docker/build-push-action v7.4.0](https://api.github.com/repos/docker/build-push-action/git/ref/tags/v7.4.0) | `c3c9e263c25d99ce0380d002d59b67737d91b0dc` | 2026-09-15T08:22:01Z |
| [docker/login-action v4.8.0](https://api.github.com/repos/docker/login-action/git/ref/tags/v4.8.0) | `8aa5831fb8d48d8f76594c7ddde61ae58019f550` | 2026-11-05T12:56:58Z |

As releases são verificáveis em `https://github.com/{repo}/releases/tag/{tag}` e pela rota API acima substituindo `git/ref/tags` por `releases/tags`. Nenhuma divergência de SHA/versão encontrada.

## Segurança e comportamento conferidos

| Verificação | Status | Evidência e limite |
| --- | --- | --- |
| Permissões explícitas mínimas | Passou | Global `{}`; jobs de validação/build com `contents: read`; só publicação tem `packages: write`. Não há `write-all`, OIDC ou permissões de PR/issues. |
| PR sem segredos de aplicação e sem publicação | Passou | Evento `pull_request`, sem `pull_request_target`/`workflow_run`; nenhuma chave LLM ou segredo de aplicação referenciado; único `secrets.GITHUB_TOKEN` é do login no job condicionado a push/main. PR usa token de leitura de conteúdo, inerente ao checkout, não token sem permissões. |
| Injeção por expressões em shell | Passou | Nenhum `run:` contém `${{ }}`; comandos são constantes. Matrizes estáticas em inputs de actions; nenhum título, corpo ou nome de branch de PR é interpolado em shell. |
| Cache | Passou | npm com lock explícito e `npm ci`; setup-uv fixa a action e usa cache de dependências padrão (confirmado no `action.yml` desse SHA). BuildKit GHA separado por imagem, sem cache de credenciais explicitado. Cache de PR fica isolado em ref de merge e não pode ser restaurado por main; não há workflow privilegiado consumindo artefato/cache do PR. Conforme [restrições oficiais de cache](https://docs.github.com/en/actions/reference/workflows-and-actions/dependency-caching#restrictions-for-accessing-a-cache). A ausência de segredos nas camadas finais depende também da T-033; não foi comprovada por build nesta revisão. |
| Publicação só após verificações em push/main | Passou | `publish-ghcr.needs` inclui os quatro grupos; `if` exige evento push e ref main; sem `always()` nem `continue-on-error`. PR não executa o job privilegiado. |
| Imagens marcadas por SHA | Passou | As quatro imagens recebem `${{ github.sha }}` completo; `latest` adicional é previsto pelo design. Namespace GHCR em minúsculas. Publicação efetiva: Não executado nesta revisão. |
| Postgres/Qdrant e healthchecks | Passou | Serviços 17.11-alpine/v1.20.2, mesmas versões do compose previsto, credencial efêmera de teste e ambiente explícito; inicialização dos serviços passou no run observado. Não equivale a aprovação da suíte Python. |

## Provas e limites

- **Passou**: `uv run --no-sync pytest infra/tests/test_dep_ci_workflow.py -q -p no:cacheprovider`, 11/11 em 0,10 s. Hash do caso congelado permanece `73f873954801ab5fff2375b7ba8c65a22cd4d79fb07cdb7eb11cb22c673dfa4a`, igual ao G3. Casos são predominantemente estruturais: não detectaram F1 nem a divergência F2.
- **Falhou**: `uv run validar-governanca` na retomada local: dois hashes da T-038 divergentes (`test_vizinhos_subsecao.py` e `test_vizinhos_prefixo.py`). Falha externa ao escopo; não corrigida aqui. O checkout recebeu commits concorrentes durante a revisão; esse resultado descreve a observação inicial, não é diagnóstico do HEAD posterior.
- **Falhou**: validador no commit revisado no [job 143228688805](https://github.com/CaiqueSBrito/training-system/actions/runs/46813316184/job/143228688805): hash aprovado de `apps/api/tests/test_api_csrf_recuperacao.py` na T-037 divergente. A evidência verde anterior do executor não demonstra o estado desse run.
- **Falhou**: quatro builds de imagem no run `46813316184`; no [job api](https://github.com/CaiqueSBrito/training-system/actions/runs/46813316184/job/143228689114), log confirma `failed to read dockerfile: open Dockerfile: no such file or directory`. Dockerfiles da dependência T-033 não estão no commit. Não atribuir essa falha ao Buildx ou à segurança do cache.
- **Falhou**: job web real, F1; lint/typecheck e instalação npm passaram, teste OpenAPI falhou, build não executou.
- **Não executado**: suíte completa e builds locais pelo revisor, para não interferir nos recursos e arquivos compartilhados de outros workers. Nenhuma chamada real a LLM, nenhum segredo lido.
- **Bloqueado**: conclusão integral verde do CI e publicação real por SHA, diante de F1, das falhas observadas de governança e da dependência T-033 ausente no commit. Na consulta final o run ainda estava `in_progress` com job Python rodando; não se presume seu resultado nem se solicita rerun.

O orquestrador deve encaminhar F1 ao executor, resolver F2 conforme a autoridade do delta, acompanhar as pendências externas e solicitar nova revisão do workflow corrigido. Aceite G4 permanece fora desta revisão.
