# T-043 — revisão anthropic (DEP-AUD-001, DEP-SEN-001, C9)

Revisor: anthropic (Claude Code, worker Orca, tarefa `task_3a2ab63c11f5`, despacho `ctx_79a1dede18e4`), 2026-12-03. Somente leitura, exceto este arquivo.
Objeto: commit `2b65c63` (autor openai): `apps/api/src/training_api/{app.py,auth.py,browser.py,csrf.py,limits.py,security.py,data/common_passwords.txt}`, `infra/compose.prod.yaml` (healthcheck), testes `test_api_security_t043.py` e `test_security_events_t043.py`, `evidencias/T-043/`.

**Veredito: Reprovado.** Há um achado bloqueante (A1): o build da web quebra, porque o OpenAPI versionado em `apps/web` não traz a rota nova. O A2 também precisa ser corrigido para cumprir o ASVS 6.2.4, que o requisito cita. O resto está correto ou é ressalva.

## Verificações

| Critério | Status | Base |
| --- | --- | --- |
| Eventos exigidos por DEP-AUD-001 | Passou | `security.py`: `login` (sucesso e falha pelo status), `rate_limit` (429), `unauthorized` (401), `csrf_rejected` e `origin_rejected` (marcados em `csrf.py` e `browser.py`), `forbidden` (outros 403), `resource_not_found` (404 só com usuário autenticado, que é a resposta a recurso de outro dono), `password_change`, `logout`, `logout_all`, `account_delete` e `document_delete`. Os dois últimos são mapeados pelo template da rota; as rotas reais pertencem à T-044 |
| Horário UTC, resultado, chaves HMAC de usuário e de origem | Passou | Esquema fechado: `timestamp` (`datetime.now(timezone.utc)`), `event`, `result`, `status`, `user_key`, `origin_key`. `user_key` = `attempt_key` (HMAC-SHA256 com `API_ATTEMPT_KEY_SECRET`) do e-mail normalizado, definido em `reserve_login` e em `current_user`. `origin_key` = HMAC da rede /32 ou /64. Quando não há identidade ou origem válida, o valor é `null` e nada é inventado |
| Sem e-mail, senha, token ou conteúdo no log | Passou | O dicionário registrado só tem os seis campos acima; nada de corpo, caminho recebido (o evento usa o template da rota), cabeçalho ou mensagem de exceção. O caso `test_DEP_AUD_001_login_failure_limit_and_privacy` cobre o cenário do delta: 3 falhas mais o 429, com a chave HMAC da conta e sem e-mail, senha nem IP em claro. `test_DEP_AUD_001_actions_and_refusals` confere a ausência de e-mail, senhas, token de sessão e CSRF |
| Lista de senhas comuns no cadastro e na troca | Passou (com A2) | `UserManager.validate_password` compara com `casefold`. `create()` chama `validate_password` antes de buscar o e-mail, e `/auth/change-password` chama `validate_password(new_password, snapshot)`. Testes parametrizados nos dois caminhos |
| E-mail e nome do produto no cadastro e na troca | Passou (com A3) | `'training' in folded` e `user.email.casefold() in folded`. `UserCreate` e `User` têm `email`, então valem nos dois caminhos |
| `logout-all` exige CSRF | Passou | `dependencies=[Depends(require_csrf)]`. O teste cobre sem sessão (401) e CSRF ausente, de outra sessão ou inválido (403), sem efeito na outra sessão |
| `logout-all` revoga as outras sessões | Passou | Lock `FOR UPDATE` do usuário, revalidação do token atual dentro do lock e `DELETE` de `AccessToken` do mesmo `user_id` com `token != digest(cookie)` (o banco guarda o digest; `TokenDatabase.get_by_token` confirma). A sessão atual e as de outro dono continuam válidas; resposta 204 com `no-store`. É idempotente |
| `openapi_url` desligado em produção | Passou | `openapi_url='/openapi.json' if settings.docs_enabled else None`; o compose de produção tem `API_DOCS_ENABLED: "false"`. Teste C9: `/openapi.json`, `/docs` e `/redoc` dão 404 e `/healthz` dá 200 |
| Healthcheck do compose | Passou (inspeção) | Só a URL do healthcheck mudou, para `/healthz`, que é registrado sem condição e fica fora do schema. O mesmo processo e o mesmo host de antes atendem a rota. O stub em `infra/tests/test_dep_prx_caddy.py:144` é um servidor de teste próprio e não é afetado. O compose não foi executado |
| Guarda do OpenAPI no build da web (WEB-TIP-001) | **Falhou** | Ver A1 |
| Casos congelados íntegros | Passou | `sha256sum` dos dois arquivos confere com `casos_aprovados` (`49a1a96d…`, `e38264aa…`) |
| Testes novos (uma execução, segredos efêmeros) | Passou | `API_ATTEMPT_KEY_SECRET` e `API_CSRF_SECRET` = `secrets.token_hex(32)` distintos, só no ambiente do processo; `uv run --no-sync --env-file .env pytest -q apps/api/tests/test_api_security_t043.py apps/api/tests/test_security_events_t043.py` → **18 passed in 7.39s** |
| Log de acesso da borda (Caddy) sem cabeçalhos sensíveis | Não se aplica | Parte do C1 que cabe a `avaliacao-observabilidade`, fora do escopo da T-043 |

## Achados

### A1 — bloqueante: o OpenAPI versionado da web diverge e o `prebuild` falha

A rota `POST /auth/logout-all` entra no schema da api, mas `apps/web/openapi.json` e `src/api/schema.d.ts` não foram regenerados. Executei `node apps/web/scripts/check-openapi.mjs` (é o `prebuild`) na árvore atual, com HEAD `2b65c63` e `apps/web` sem alterações locais:

```
Erro (WEB-TIP-001): .../apps/web/openapi.json diverge do OpenAPI atual da apps/api. Rode "npm run openapi:generate" e revise os tipos.
EXIT=1
```

Comparei o schema atual com o versionado. A única diferença é o caminho `/auth/logout-all`: os outros caminhos e os `components.schemas` são iguais, então a quebra vem da T-043. O desligamento do `openapi_url` não causa a quebra, porque os scripts chamam `app.openapi()` diretamente e isso funciona com `openapi_url=None`. A consequência é que `npm run build` falha no job da web do CI (`.github/workflows/ci.yml:159`) e no `apps/web/Dockerfile:43`, e nenhuma imagem nova da web é gerada. Existe `evidencias/T-045/web-openapi-sync.txt` registrando um `openapi:generate` (HEAD `d39d00c`), mas o resultado dele não está nesta árvore.

**Correção:** `npm run openapi:generate` em `apps/web`, conferir o diff (só `/auth/logout-all`) e versionar `openapi.json` e `schema.d.ts`. As pastas são do papel `frontend`, então o orquestrador precisa encaminhar. O relatório da T-043 também deveria registrar essa checagem.

### A2 — média: a lista embarcada não atende ao ASVS 6.2.4 que o requisito cita

`data/common_passwords.txt` tem 54 entradas, e só 39 têm 12 caracteres ou mais (`password_min_length = 12`). As outras 15 nunca chegam à comparação. O ASVS 6.2.4 pede no mínimo as 3000 senhas mais comuns que obedecem à política de tamanho, e o DEP-SEN-001 cita esse item. O relatório reconhece a limitação ("seleção finita"). O cenário do delta (`123456789012`) passa, mas o controle é nominal.

**Correção, sem dependência nova:** embarcar uma lista com pelo menos 3000 entradas de 12 caracteres ou mais, de fonte pública com licença compatível (por exemplo, recortes do SecLists filtrados pelo tamanho mínimo), com a origem e o filtro anotados no cabeçalho do arquivo. Outra saída é o humano registrar o tamanho reduzido como risco aceito.

### A3 — baixa: a checagem de e-mail só pega o endereço inteiro

`user.email.casefold() in folded` recusa `xalice@example.comx`, mas aceita `alice2026alice!` ou `Alice@Senha-Forte`. A letra do requisito ("contenham o e-mail") está cumprida. O ASVS 6.2.11 sugere recusar também as palavras de contexto, e o comum é incluir a parte local (`alice`), com um tamanho mínimo da parte local para não recusar senhas por coincidência.

### A4 — informativa: o logger pode duplicar linhas

`training_api.security` ganha um `StreamHandler` próprio e mantém `propagate=True`. Se o processo configurar um handler na raiz (por exemplo, `--log-config` do uvicorn ou `basicConfig`), cada evento sai duas vezes. Hoje nada no código ou no compose configura a raiz, então não há efeito atual. Basta `log.propagate = False`, ou deixar a configuração ao processo.

## Ressalvas (sem ação na T-043)

- A comparação com `'training'` também recusa senhas legítimas com essa palavra (por exemplo, `my-training-plan-2026`). É o que o requisito pede e é o comportamento esperado.
- Um 403 de CSRF vindo de `require_csrf` antes de `current_user` registra `user_key = null`. Atende ao requisito, porque a origem continua identificada.
- O commit também referencia a T-045 (`Refs: T-043, T-045`) e inclui `evidencias/T-045/revisao-contracts-google.md`. Isso não afeta esta revisão.

## Próximos passos

1. Corrigir A1 (papel `frontend`, por encaminhamento do orquestrador) e repetir `check-openapi.mjs`.
2. Corrigir A2, ou o humano registrar o risco aceito; A3 e A4 são opcionais.
3. Fazer uma nova revisão focal das correções.
