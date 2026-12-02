# Reavaliação independente OpenAI R2 — T-034

Data: 2026-12-02. Autor das correções: google; revisor: openai. Commit: `3d4fd2888e25add1918b389594c4219a69004c34`.

**Veredito: correções F1 e F2 aprovadas por inspeção; comprovação integral de DEP-CI-001 Bloqueado.** Não representa aceite G4 nem aprovação de uma execução completa do CI.

## Escopo e integridade

Revisados o diff R2, workflow completo, tarefa, registro de alteração autorizada do caso e parecer anterior. AGENTS.md e retomada de sessão cumpridos. O checkout compartilhado contém alterações de outras tarefas; `git diff 3d4fd28 -- .github/workflows/ci.yml infra/tests/test_dep_ci_workflow.py` está vazio. Nenhum produto, tarefa ou caso foi editado nesta revisão; único arquivo escrito é este relatório.

- Workflow SHA-256: `a8b3d8dbb03c5f2d0fd87655c4b41dea8f0e6670c248c27b123bac905e5f0bf6`.
- Caso SHA-256: `6e565b026fa152dc2f6786fcfe0c05f66c4be9a7fee0acfae53a9d0483a123de`, igual ao registrado na tarefa. A alteração de F2 tem autorização por delegação e diff em `alteracao-caso.txt`.

## Achados anteriores

| Achado | Status | Reavaliação |
| --- | --- | --- |
| F1 — job web sem uv/Python | Passou | Antes de npm/test/build, o job instala uv e Python com os mesmos SHAs já conferidos na R1; usa `.python-version` e `uv sync --frozen --package training-api`. O override `working-directory: .` executa o sync na raiz, apesar do default `apps/web`. Os consumidores reais do OpenAPI permanecem. A correção elimina a ausência de ferramenta identificada na R1; sua execução no GitHub ainda não foi comprovada nesta R2. |
| F2 — eventos restritos a main | Passou | `on: push:` e `pull_request:` sem filtros cobrem branches de trabalho e destinos de PR. O caso autorizado foi ajustado para exigir ausência de filtros de branch; 11 verificações passaram. A publicação continua condicionada a push com `github.ref == 'refs/heads/main'`, depois dos quatro grupos de verificações. |

O diff não altera os sete SHAs das actions, permissões, caches ou etiquetas das imagens conferidos na R1; apenas reutiliza setup-uv/setup-python no job web e remove filtros dos eventos. Não introduz `${{ }}` em `run:`, novo segredo ou `packages: write` nos jobs de PR. Não foi encontrada regressão nesses controles. A R2 não adicionou caso específico para a preparação Python do job web; a confirmação real abaixo continua necessária.

## Verificações executadas

- **Passou** — `uv run validar-governanca`: `governança OK: 10 mudança(s), 38 tarefa(s), 48 requisito(s) na spec viva`.
- **Passou** — `uv run --no-sync pytest infra/tests/test_dep_ci_workflow.py -q -p no:cacheprovider`: 11 passaram em 0,10 s.
- **Passou** — consulta da execução pelo SHA completo via `gh run list --repo CaiqueSBrito/training-system --commit 3d4fd2888e25add1918b389594c4219a69004c34 --limit 5 --json databaseId,headSha,status,conclusion,event,url` e `gh run view 46814017287 --repo CaiqueSBrito/training-system --json status,conclusion,headSha,event,jobs`. O filtro inicial com SHA curto retornou lista vazia; a consulta por SHA completo localizou o run correto.

## Execução real deste push

[Run 46814017287](https://github.com/CaiqueSBrito/training-system/actions/runs/46814017287), evento `push`, `headSha` igual ao commit revisado. A API retornou `status: completed`, `conclusion: cancelled`, `jobs: []`. Não há logs de jobs para confirmar instalação de uv, suíte Python, teste OpenAPI, build web, builds Docker ou publicação nesta execução. Não foi apurada causa do cancelamento e não se atribui o cancelamento à lógica do workflow. Nenhum rerun foi solicitado.

| Prova de integração | Status | Motivo |
| --- | --- | --- |
| Job web real após F1 | Bloqueado | Run cancelado sem jobs; não há prova de teste/build concluídos na R2. |
| Validador e testes Python no run R2 | Bloqueado | Run cancelado sem jobs, embora validador local tenha passado. |
| Builds de api/worker/web/backup | Bloqueado | Dependem dos Dockerfiles da T-033 disponíveis no commit executado; dependência ainda pendente, conforme despacho. O run R2 tampouco executou jobs. Não constitui falha da T-034. |
| Publicação real por SHA após todos os gates | Bloqueado | Sem execução completa e com dependência de imagens pendente; nenhum sucesso de publicação inferido da configuração. |

As falhas históricas da R1 permanecem registradas no relatório original; este relatório distingue a correção revisada da ausência de prova operacional da R2. Não há novo achado impeditivo no diff de F1/F2. Resta ao orquestrador acompanhar a T-033 e obter execução completa do workflow corrigido para fechar DEP-CI-001 e considerar G4.
