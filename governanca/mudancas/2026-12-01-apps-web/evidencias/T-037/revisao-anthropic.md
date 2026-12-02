# Revisão anthropic — T-037

Revisor: anthropic (Claude Code, worker Orca `task_3c9bc771e619`, dispatch `ctx_cfbc0a4b9905`). Revisão somente de leitura do commit `1ddf10d` (autor openai). O único arquivo escrito foi este. Nenhum commit.

Lido: `AGENTS.md`, `delta.md` (AUT-CSR-002), `tarefas/T-037.md`, todo `evidencias/T-037/`, ADR-0017, `governanca/specs/api/spec.md` (AUT-CSR-001), as revisões da T-030 (`revisao-openai.md` F2, `revisao-seguranca-llm.md` S4) e as da T-029 (`revisao-anthropic.md` nits 1–4, `revisao-seguranca-llm.md` A1/O1/O2). Revisei o diff de `apps/api/src` e `.env.example`, além de `auth.py`, `csrf.py`, `browser.py`, `app.py` e `document_routes.py` como estão no commit.

## Veredito

**Aprovado com ressalvas.** Não há achado bloqueante no código. AUT-CSR-002 está implementado e AUT-CSR-001 continua valendo. A1, O1 e O2 da segurança da T-029 e os quatro nits da revisão anthropic da T-029 foram corrigidos e têm casos de teste. Antes do aceite (G4) e do deploy, duas ressalvas pedem ação de outros papéis: R1 (texto da ADR-0017) e R2 (o deploy precisa do novo segredo).

## Execução nesta revisão

| Verificação | Status | Detalhe |
| --- | --- | --- |
| `uv run pytest apps/api -q`, uma execução, com `API_ATTEMPT_KEY_SECRET` e `API_CSRF_SECRET` efêmeros (`secrets.token_urlsafe(32)`, sem registro dos valores) | Passou | `208 passed in 113.24s`, exit 0. Bate com `pytest.txt` (208). |
| `apps/api` no working tree igual a `1ddf10d` | Passou | `git diff --stat 1ddf10d -- apps/api` vazio. |
| SHA-256 dos 3 casos novos contra `casos_aprovados` do frontmatter | Passou | `cdfff410…e8df` (csrf_recuperacao), `7e8339db…376ee` (nits), `30ef0b9c…ad86` (seguranca). |
| SHA-256 dos 17 arquivos preexistentes contra `casos-antes.json` e os hashes congelados da T-024, T-025, T-026 e T-029 | Passou | Os 17 hashes atuais são idênticos à baseline, incluindo `test_api_documentos.py` e `api_documentos_support.py` (T-029), `test_api_auth.py`, `conftest.py` e `api_auth_support.py` (T-024), `test_api_chat.py` e `api_chat_support.py` (T-025) e `test_openapi_contratos.py` (T-026). |
| `uv run validar-governanca` | Não executado | Fora do que o despacho autorizou rodar; vale o `validador.txt` do executor. |
| Prova HTTP em socket real (`run_documentos_http_real.py`) | Não executado | Não foi pedida. Veja O3. |

## Conferência por requisito e ponto pedido

### AUT-CSR-002: recuperar o token CSRF da sessão

| Ponto | Status | Onde / por quê |
| --- | --- | --- |
| `GET /auth/csrf` exige sessão válida | Passou | `app.py`, `recover_csrf` com `Depends(current_user)`: mesma checagem das outras rotas (43 caracteres, sessão no banco, expiração absoluta e por inatividade, usuário ativo). Casos: cookie ausente, inválido e `a*43` dão 401. Sessão com 8 dias ou 2 h ociosa dá 401. |
| Exige mesma origem | Passou | `Depends(require_same_origin)`: `Origin` diferente ou `Sec-Fetch-Site: cross-site` dá 403. Não há CORS em `apps/api/src` (grep), então outro site não consegue ler a resposta. |
| `no-store` em sucesso e em erro | Passou | Cabeçalho na rota e `DocumentsNoStore`, que agora cobre `/auth/csrf`. Os casos de 200, 401, 403 e 405 conferem o cabeçalho. |
| Não invalida outras abas | Passou | O token é determinístico por sessão, e a recuperação não grava nada nem rotaciona. O caso de duas abas confirma `first == second == session.csrf` e que os três tokens passam pelo CSRF. |
| Resposta sem `Set-Cookie` e sem POST | Passou | O helper `recover` verifica a ausência de `set-cookie`. `POST /auth/csrf` dá 405. |
| Cenário "recarregou a aba, consegue sair e trocar a senha" (F2/S4 da T-030) | Passou | `test_AUT_CSR_002_reload_recupera_token_para_mutacao[logout|change-password]` usa só o cookie e termina em 204, com a sessão revogada depois. |

### HMAC e tempo constante

- `session_csrf(token, secret) = HMAC-SHA256(API_CSRF_SECRET, token bruto da sessão)`, em hex de 64 caracteres. O token de sessão tem 256 bits aleatórios (`token_urlsafe(32)`) e a chave é secreta, então a saída é imprevisível para quem não tem os dois. Expor o HMAC não revela o token de sessão. **Passou.**
- `API_CSRF_SECRET` é obrigatório e separado de `API_ATTEMPT_KEY_SECRET`, fica `repr=False` e é validado em `__post_init__` e em `from_env`. Há caso para ausente, vazio, repr e `.env`. **Passou.**
- Comparação em `csrf.py`: o único retorno antecipado acontece para token ausente ou com mais de 64 caracteres, e isso revela só o comprimento do valor que o próprio cliente mandou. Depois, os dois `compare_digest` rodam sempre sobre digests SHA-256 ASCII de tamanho fixo, combinados com `|` (sem curto-circuito). **Passou.**
- O banco continua guardando só `digest(csrf)`, o que mantém o caso congelado `test_A10_only_session_and_csrf_digests_stored`. Não há migração. **Passou.**

### Rotação na troca de senha e no logout; sessões antigas

- Logout: `destroy_token` apaga a linha da sessão. O HMAC do token antigo perde a utilidade, porque `current_user` e `require_csrf` falham antes de comparar. **Passou** (caso `reload…[logout]` mais `me == 401`).
- Troca de senha: `delete(AccessToken).where(user_id == …)` apaga **todas** as sessões do usuário e devolve o cookie de logout. O próximo login cria um token novo (`write_token`), portanto um CSRF novo. Não há fixação: o login sempre gera o token de sessão no servidor. **Passou.**
- Token de outra sessão do mesmo usuário: 403, e as duas sessões continuam válidas (`test_AUT_CSR_001_recuperado_de_outra_sessao_recusado`). **Passou.**
- Sessões criadas antes do upgrade, com CSRF aleatório guardado: o caminho `stored_valid` mantém o token antigo, e o caminho `derived_valid` aceita o recuperado. Há caso. **Passou.** Veja O1 sobre manter esse caminho de compatibilidade.

### Um envio por dono e prazo do corpo (A1 da T-029)

- A admissão fica toda sob `threading.Lock`, sem `await`. O dono que já está no conjunto recebe 429 `ingestoes_simultaneas`, que é membro válido do enum de `RecusaEnvio` (`documentos.py:104`), antes de ocupar a vaga global e antes de ler o corpo. Quando o semáforo está cheio, a resposta é 503 e o dono não entra no conjunto. **Passou.**
- Vazamento de vaga: entre `owners.add` e o `try:` não há ponto de suspensão, então um cancelamento não cai nesse intervalo. O `finally` tira o dono do conjunto e solta a vaga sob o mesmo lock em todos os caminhos: sucesso, 413, 408, 429/415 de domínio, `ClientDisconnect` (vira 503 pelo `except Exception`) e `CancelledError` (`BaseException`, que passa direto pelo `finally`). O `to_thread.run_sync` do anyio 4.16 não é abandonável por padrão, então a vaga só é liberada depois que a thread de `precheck`/`store` termina. Assim, não sai um segundo envio do mesmo dono enquanto o primeiro ainda grava. **Passou** por inspeção. Os casos cobrem sucesso e 408. Disconnect e cancelamento não têm caso próprio (N1).
- `fail_after(documents_body_timeout_seconds)` envolve toda a leitura, com prazo total que não reinicia a cada bloco. Estourado o prazo, a resposta é 408 `no-store` sem pedido, conteúdo nem job (`counts == (0,0,0)`), e logo depois um envio normal passa. **Passou.**
- Caso da correção (c) da T-029: com um envio lento de alice, outros 3 envios dela dão 429 sem ler o corpo, o envio de bob dá 202 e o conjunto termina vazio. **Passou.**

### Nits da T-029

| Item | Status | Detalhe |
| --- | --- | --- |
| nit 1 / O1: cópia dupla de 20 MiB | Passou | `BytesIO` acumula até teto+1 e `getvalue()` devolve o buffer sem copiar, porque não há escrita depois. O caso com `tracemalloc` limita o pico da leitura a menos de 1,6× o corpo. Ele não mede o parser nem o driver, como o próprio executor declara. |
| nit 2: import privado do Starlette | Passou | `starlette._utils` saiu. O caminho vem de `scope['path']`, e `root_path` só é removido na fronteira de segmento, com caso de `root_path='/api'`. |
| nit 3: UUID malformado dava 422 | Passou | Agora dá o mesmo 404 `{"detail":"Not Found"}` com `no-store`. Efeito colateral em N2. |
| nit 4: 503 fora do OpenAPI | Passou | `UploadError` e `Retry-After` publicados. O 408 também. |
| O2: `X-File-Name` não ASCII | Passou | `encoded.isascii()` dá 400 antes de ler o corpo, com caso. |

## Ressalvas (fora do escopo do executor, antes de G4/deploy)

- **R1 — governança (médio): ADR-0017 item 7 está desatualizado.** O texto aceito diz que "cada sessão tem um token CSRF **aleatório** […] ligado ao token da sessão no banco". Agora o token é derivado por HMAC do token de sessão com `API_CSRF_SECRET`, que é um segredo novo de operação. Para quem não tem a chave, o resultado é tão imprevisível quanto o aleatório, e a ligação com a sessão ficou mais forte, mas a ADR aceita prevalece sobre a decisão local (`decisao-csrf.md`). O arquiteto, com o humano, precisa registrar a mudança (emenda da ADR-0017 ou nota de revisão) e incluir `API_CSRF_SECRET`, sua rotação e o compartilhamento entre réplicas.
- **R2 — deploy (médio): `API_CSRF_SECRET` não está no design do deploy.** `governanca/mudancas/2026-12-01-deploy-producao/design.md:79` lista `API_ATTEMPT_KEY_SECRET` entre as variáveis e os segredos da `api`, mas não `API_CSRF_SECRET`. Sem ele, `ApiSettings` falha e a API não sobe. Os testes não versionados de `infra/tests/` já citam a variável, então isso parece estar em andamento na T-032/T-033. Precisa estar no design e na infra antes do deploy.

## Achados no escopo da T-037 (não bloqueiam)

1. **nit N1 — falta caso de teste para liberar a vaga em desconexão ou cancelamento.** `test_api_documentos_seguranca.py` cobre sucesso e 408. Desconexão do cliente (`http.disconnect`, que vira 503) e cancelamento da tarefa só estão garantidos por inspeção do `finally`. Um caso ASGI mandando `http.disconnect` no meio do corpo e conferindo `document_upload_owners == set()` fecharia a lacuna.
2. **nit N2 — o OpenAPI perdeu `format: uuid` em `GET /documents/{pedido_id}`.** O parâmetro passou de `UUID` para `str`, e o esquema agora diz só `string`. O tipo TypeScript não muda e `test_openapi_contratos.py` continua verde, mas a documentação ficou menos precisa. Uma alternativa é manter `UUID` e tratar o `RequestValidationError` dessa rota como 404.
3. **nit N3 — `apps/api/README.md` não cita `API_CSRF_SECRET`, `/auth/csrf` nem `DOCUMENTS_BODY_TIMEOUT_SECONDS`.** O README documenta `API_ATTEMPT_KEY_SECRET` (linha 33), está na pasta do executor e é o lugar onde o operador procura.
4. **nit N4 — o alias `DOCUMENTS_BODY_TIMEOUT_SECONDS` foge do prefixo `API_`.** Ele cria uma exceção no carregador de configuração (`config.py`), que nos outros campos só lê `API_*`. Funciona e tem caso, mas duas grafias para um mesmo valor tendem a confundir o operador. Vale padronizar numa só quando o humano decidir.

## Observações (sem ação obrigatória)

- **O1 — validade do caminho `stored_valid`.** Ele aceita o digest guardado da própria sessão. Para sessões novas é redundante, porque o digest guardado é o do HMAC. Ele também faz uma rotação de `API_CSRF_SECRET` **não** revogar o CSRF de sessões já abertas até elas expirarem, já que o digest antigo continua no banco. Não há risco: continua preso à sessão. Mas `decisao-csrf.md` diz que "sua rotação altera o token derivado", e o efeito real é o de aceitar os dois tokens. Esse caminho pode sair depois de `session_lifetime_seconds` contados do deploy.
- **O2 — limite por dono com várias contas.** Com o cadastro aberto, um atacante com N contas ainda ocupa até N vagas globais por no máximo `documents_body_timeout_seconds` (60 s) de cada vez. Isso é bem mais caro do que o A1 original e fica limitado pelo limite de cadastro. O limite é por processo, e o executor declara isso. Risco residual aceitável para o escopo, a registrar para o papel `seguranca-llm`.
- **O3 — runner real congelado.** `run_documentos_http_real.py` (hash da T-029, inalterado) passa `os.environ` ao subprocesso e só define `API_ATTEMPT_KEY_SECRET`. Agora ele também precisa de `API_CSRF_SECRET` no ambiente, senão a API não sobe. Isso não exige editar o caso, só lembrar ao rodá-lo. O mesmo vale para `apps/web/e2e/run_e2e_api.py`, que fica com o papel frontend.
- A `web` precisa regenerar os tipos (`CsrfResponse`, `UploadError`, 408 e 503). Isso está registrado em `interface.md` e é do papel frontend.

## Pontos conferidos sem achado

- Nenhum mock ou stub em código de produto. Nenhuma dependência nova (`hmac`, `io` e `anyio.fail_after` são da biblioteca padrão ou de dependência já existente). `apps/web`, os casos congelados e o frontmatter não foram tocados pelo executor (`git show --stat 1ddf10d`).
- O commit traz `Refs: T-037, T-029`.
- O status das evidências do executor está correto. As lacunas (revisões independentes, prova em socket) aparecem como `Não executado`, e não como `Passou`.
