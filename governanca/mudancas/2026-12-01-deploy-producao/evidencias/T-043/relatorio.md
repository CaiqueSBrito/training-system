# T-043 — C1 API, C3, C8 e C9

Executor: openai, 2026-12-03. Sem commit, dependência nova, alteração de frontmatter ou de casos congelados. G3 por delegação consta no despacho; `apps/api/tests/test_api_security_t043.py` foi criado antes da implementação. Casos ASGI suplementares em `apps/api/tests/test_security_events_t043.py`.

## Entrega

- `security.py`: logger dedicado `training_api.security`, nível INFO e saída JSON por resposta relevante, esquema fechado (`timestamp` UTC, `event`, `result`, `status`, `user_key`, `origin_key`). Não registra corpo, caminho recebido, cabeçalhos, mensagens de exceção ou credenciais. Identidade da conta pelo HMAC existente `attempt_key`, origem por `origin_key`; identidade indisponível antes de autenticar é `null`, sem inferir usuário do cookie. Falhas de origem sem endereço válido têm origem `null`.
- Eventos de login (sucesso/falha), 429, 401, 403, CSRF/origem recusados, 404 autenticado, troca de senha, logout e logout-all. Os templates de DELETE `/users/me` e `/documents/{pedido_id}` também são cobertos centralmente, para integração com a frente T-044; sua implementação real pertence àquela tarefa. Um 404 autenticado é registrado genericamente sem consultar se o recurso existe para outro dono.
- `data/common_passwords.txt`: lista local versionada, embarcada via recursos do pacote, sem acesso externo. Cadastro e troca recusam as entradas sem distinguir caixa, bem como senhas contendo o e-mail inteiro ou `training`. A lista é uma seleção finita de senhas/padrões comuns, não uma base completa de vazamentos.
- `POST /auth/logout-all`: CSRF obrigatório; lock do usuário e revalidação da sessão dentro do lock; apaga somente tokens do mesmo dono diferentes do atual. Preserva sessão atual e sessões de outros donos; resposta 204 sem cache.
- Documentação desligada também desliga OpenAPI; `/healthz` dedicado fora do schema. Só o URL do healthcheck da API foi alterado em `infra/compose.prod.yaml`.

## Prova focal única

Comando executado uma vez:

```sh
uv run --no-sync --env-file .env pytest -q apps/api/tests/test_api_security_t043.py apps/api/tests/test_security_events_t043.py apps/api/tests/test_api_auth.py
```

Saída integral: `pytest.txt`. Exit 1: **6 passed, 53 errors in 24.51s**. Os 53 erros são de preparação da fixture `app`: `ValueError: Defina API_ATTEMPT_KEY_SECRET`; os fluxos HTTP não chegaram à execução. O banco descartável foi criado/migrado pelas fixtures; isso não comprova os endpoints. Nenhuma repetição, build, lint ou teste intermediário foi executado. O validador obrigatório de início de sessão passou (10 mudanças, 47 tarefas, 65 requisitos).

| Escopo | Status | Evidência / limite |
| --- | --- | --- |
| DEP-AUD-001, esquema fechado e eventos de exclusão/403/404 | Passou | 6 casos ASGI em `test_security_events_t043.py`; handlers de teste, sem alegar exclusão real |
| DEP-AUD-001, login/429/CSRF/origem/troca/logout na API real | Bloqueado | 2 casos novos e regressão HTTP sem fixture por segredo de teste ausente |
| DEP-SEN-001, cadastro/troca | Bloqueado | 8 casos novos sem fixture por segredo de teste ausente |
| DEP-SEN-001, encerrar outras sessões | Bloqueado | caso novo sem fixture por segredo de teste ausente |
| C9, healthz e docs | Bloqueado | caso novo sem fixture por segredo de teste ausente; healthcheck alterado por inspeção |
| Regressão HTTP congelada de autenticação | Bloqueado | 41 casos existentes sem fixture por segredo de teste ausente |
| Compose em execução, imagem instalada e revisão independente | Não executado | Fora desta prova focal e sem revisão do próprio executor |

## Pendências

Autorizar uma prova focal adicional com segredos efêmeros de teste (`API_ATTEMPT_KEY_SECRET` e `API_CSRF_SECRET`) explicitamente configurados, sem alterar casos congelados nem versionar valores de segredo. Os testes não dependem dos segredos de produção. A ausência de `API_CSRF_SECRET` não foi atingida nesta execução, mas ambas as configurações são obrigatórias. Depois, revisão anthropic e segurança pelo coordenador; não há alegação de conclusão integral ou aceite G4.

## Focal complementar R2 — 2026-12-03

Autorização explícita do coordenador no despacho `ctx_a229bdac74ca`: executar uma focal complementar com os dois segredos efêmeros distintos, preservando `pytest.txt`. Executado exatamente o mesmo conjunto de arquivos da primeira focal, uma vez, com `API_ATTEMPT_KEY_SECRET` e `API_CSRF_SECRET` gerados em memória por `secrets.token_hex(32)` (32 bytes aleatórios cada, 64 caracteres), conferidos distintos e passados somente ao ambiente do subprocesso. Nenhum valor foi impresso ou gravado em arquivo de configuração.

Saída integral: `pytest-r2.txt`. Exit 0: **59 passed in 26.36s**. O resultado confirma que os erros anteriores eram de preparação; a evidência histórica `pytest.txt` foi preservada. Nenhuma alteração em produto, casos congelados ou dependências nesta complementação; sem commit.

| Escopo | Status atual | Evidência / limite |
| --- | --- | --- |
| DEP-AUD-001, esquema fechado e eventos ASGI de exclusão/403/404 | Passou | 6 casos ASGI; exclusão real continua no escopo da T-044 |
| DEP-AUD-001, login/429/CSRF/origem/troca/logout na API real | Passou | 2 casos novos sobre Postgres descartável e regressão HTTP em `pytest-r2.txt` |
| DEP-SEN-001, cadastro/troca | Passou | 8 casos novos de política, incluindo lista, e-mail e produto, mais regressão |
| DEP-SEN-001, encerrar outras sessões | Passou | sessão alheia revogada, atual e outro dono preservados; CSRF exigido |
| C9, healthz e docs | Passou | healthz 200 com OpenAPI/docs/redoc 404 quando docs desligadas; healthcheck do compose apenas inspecionado |
| Regressão HTTP congelada de autenticação | Passou | 41 casos existentes sem modificações |
| Compose em execução, imagem instalada e revisão independente | Não executado | Não fazem parte desta complementação |

As pendências de preparação da seção anterior ficam resolvidas pela R2. Permanecem revisão anthropic e segurança pelo coordenador, integração das exclusões reais com T-044 e verificação operacional do compose; nenhum aceite G4 foi atribuído pelo executor. Validador de início desta complementação: Passou (10 mudanças, 47 tarefas, 65 requisitos).
