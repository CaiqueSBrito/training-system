# T-042 — Revisão OWASP ASVS 5.0 nível 2

Revisor: subagente `security-reviewer` (papel `seguranca-llm`, provedor anthropic). Não construiu o código. Revisão só de leitura no HEAD atual, em 2026-12-03. Não li `.env`, não executei nada, não chamei provedores e não editei código.

**Veredito: Falhou.** Encontrei 9 achados novos: 0 críticos, 0 altos, 4 médios, 4 baixos e 1 informativo. Não há regressão nas correções anteriores (T-024/T-025/T-028/T-030/T-033). B11 (CSP com `unsafe-inline`) continua como **risco já registrado**. Por isso aparece como Falhou na tabela, mas não como achado novo.

## Achados

### ASVS-01 — Senhas comuns e vazadas não são recusadas
- **Severidade:** Média. **OWASP:** ASVS 6.2.4 (N1), 6.2.11 e 6.2.12 (N2); Top 10 A07.
- **Onde:** `apps/api/src/training_api/auth.py:74-78` (`validate_password`). A função só confere o tamanho, entre `password_min_length=12` (`config.py:48`) e 1024. O cadastro (`app.py:102-118`) e a troca de senha (`app.py:198-201`) usam essa mesma função.
- **Como explorar:** alguém cadastra ou troca a senha para `123456789012` ou `senha1234567`, e a API aceita. Um atacante pode então fazer *password spraying* com listas de senhas comuns contra muitas contas. O limite é de 5 falhas por conta e 20 por origem a cada 15 minutos (`config.py:49-51`). Com muitas origens, o ataque continua viável. [INFERENCE: não testei com origens distribuídas.]
- **Correção:** recusar senhas de uma lista embarcada com pelo menos as 3.000 mais comuns, além de palavras do contexto (e-mail, "training"). Para 6.2.12, usar uma lista local de senhas vazadas ou k-anonymity, mas isso é dependência ou serviço novo e precisa do humano (regra 5).
- **Dono:** backend-api.

### ASVS-02 — Não há MFA
- **Severidade:** Média. **OWASP:** ASVS 6.3.3 (N2); A07.
- **Onde:** `docs/adr/0017-autenticacao-propria.md:35,40`. As rotas são só cadastro, login, logout, `me` e troca de senha (`app.py:102-201`).
- **Como explorar:** quem obtém uma senha reutilizada ou vazada entra sem nenhum segundo fator e chega aos documentos e à linhagem do titular.
- **Correção:** o humano decide entre implementar TOTP/WebAuthn (dependência nova) ou registrar em ADR o risco aceito, desviando do N2.
- **Dono:** arquitetura + backend-api.

### ASVS-03 — Eventos de autenticação e autorização não ficam registrados
- **Severidade:** Média. **OWASP:** ASVS 16.3.1, 16.3.2 e 16.3.3 (N2); A09.
- **Onde:** o login (`app.py:120-147`), o logout (`app.py:164-170`), a troca de senha (`app.py:172-230`), o `current_user` 401 (`auth.py:183-196`) e o CSRF 403 (`csrf.py:22-32`) não emitem nenhum log. O Uvicorn roda com `--no-access-log` (`infra/compose.prod.yaml`, serviço `api`). Os registros em `auth_attempt` servem só para cota e são apagados (`limits.py`, `purge_expired`, `release_login`).
- **Como explorar:** credential stuffing, troca de senha por um invasor ou varredura de IDs (`/documents/{id}`, `/lineage/*`) não deixam trilha. O titular e o operador não conseguem investigar um incidente nem cumprir o dever de comunicar um incidente de segurança (LGPD, art. 48).
- **Correção:** criar um log de segurança estruturado com evento, resultado, `user_id` ou HMAC do e-mail, chave de origem já em HMAC (`origin_key`) e horário UTC. Não registrar senha, token nem e-mail em claro. Cobrir login com sucesso e falha, 429, logout, troca de senha, 401/403 e 404 de recurso de outro dono. Definir a retenção no runbook.
- **Dono:** backend-api + observabilidade.

### ASVS-04 — O titular não consegue apagar conta nem documentos
- **Severidade:** Média. **OWASP:** ASVS V14.2 (proteção de dados sensíveis: exclusão e retenção); LGPD art. 18, IV e VI, e art. 16.
- **Onde:** as únicas rotas são as de `app.py:102-172`, `document_routes.py:99,166,171` e `chat_routes.py:61,229,238`. Nenhuma é `DELETE` nem exclusão de conta. Os documentos ficam no banco (`document_routes.py:74-77`, `repo.create(... data=data)`), e os chunks ficam no Qdrant. Não há prazo de retenção.
- **Como explorar:** não é um ataque. É uma falha de conformidade. Um pedido de eliminação feito pelo titular só pode ser atendido com SQL manual nos dois bancos e nos backups.
- **Correção:** criar `DELETE /documents/{id}` e `DELETE /users/me`, ambos com reautenticação e CSRF, apagando em cascata a linhagem, os pontos no Qdrant (filtro por dono) e os jobs. Documentar no runbook como a exclusão vale para os backups, que expiram em até 4 semanas.
- **Dono:** backend-api + lineage/retrieval + operação.

### ASVS-05 — HSTS sem `includeSubDomains`
- **Severidade:** Baixa. **OWASP:** ASVS 3.4.1 (N2 exige que a política cubra subdomínios); A02.
- **Onde:** `infra/Caddyfile:22` traz `Strict-Transport-Security "max-age=31536000"`.
- **Como explorar:** um subdomínio irmão servido por HTTP pode ser usado por um atacante na rede para injetar cookies sem o prefixo `__Host-` no domínio pai. Isso pode afetar outras aplicações. O cookie de sessão `__Host-` está protegido. [INFERENCE: depende de existir um subdomínio irmão.]
- **Correção:** `max-age=31536000; includeSubDomains`, depois de confirmar com o humano que todo o domínio já usa HTTPS.
- **Dono:** infra.

### ASVS-06 — Não dá para ver nem encerrar outras sessões
- **Severidade:** Baixa. **OWASP:** ASVS 7.5.2 e 7.4.3 (N2).
- **Onde:** o logout apaga só o token atual (`app.py:169`). A única forma de revogar todas as sessões é trocar a senha (`app.py:223`).
- **Como explorar:** um cookie roubado vale por até 7 dias de vida absoluta e 1 hora de inatividade (`config.py:46-47`, `database.py:63-67`). O titular só consegue revogá-lo trocando a senha.
- **Correção:** criar `GET /users/me/sessions` e `POST /auth/logout-all`, com CSRF e reautenticação. Na troca de senha, informar que todas as sessões foram encerradas.
- **Dono:** backend-api + frontend.

### ASVS-07 — Tráfego interno em texto claro (Postgres e Qdrant)
- **Severidade:** Baixa. **OWASP:** ASVS 12.3.1 e 12.3.3 (N2).
- **Onde:** `infra/compose.prod.yaml` usa `QDRANT_URL: http://qdrant:6333` e Postgres sem `sslmode` (`api`, `worker`, `backup`). As redes `backend` e `edge` são `internal: true` e ficam num único host, o que reduz o risco.
- **Como explorar:** só um contêiner já comprometido na rede `backend` poderia ler a chave do Qdrant e as credenciais do Postgres em trânsito. [INFERENCE]
- **Correção:** ativar TLS no Postgres e no Qdrant, ou registrar em ADR o risco aceito (rede bridge interna num host único) como desvio do N2.
- **Dono:** infra.

### ASVS-08 — Não há varredura automática de vulnerabilidades nas dependências
- **Severidade:** Baixa. **OWASP:** ASVS 15.2.1 e 15.1.1; A03 (cadeia de suprimentos).
- **Onde:** `.github/workflows/ci.yml` não tem `pip-audit`, `npm audit`, OSV, Trivy nem Dependabot. A busca por `audit|osv|trivy|dependabot|codeql|sbom` não achou nada. As versões estão fixadas com hash (ver T-033 R4), mas nada avisa quando sai uma CVE.
- **Correção:** com aprovação do humano (é ferramenta nova), rodar OSV ou `pip-audit` e `npm audit --omit=dev` na CI, além de uma varredura das imagens.
- **Dono:** infra/CI.

### ASVS-09 — Enumeração de contas pelo cadastro
- **Severidade:** Informativa. **OWASP:** ASVS 6.3.8 (N3, fora do N2).
- **Onde:** `app.py:113-118` devolve `REGISTER_USER_ALREADY_EXISTS`. A cota de cadastros, 5 por origem por hora (`config.py:52-53`), atenua o problema.
- **Correção:** só se o N3 virar meta. A saída seria resposta uniforme com confirmação por e-mail, que hoje está fora da v1 (ADR-0017).
- **Dono:** backend-api.

## Riscos já registrados (sem repetir)
- **B11:** CSP com `script-src 'unsafe-inline'` (`apps/web/next.config.ts:7`). Continua aberto.
- N1/R7-1, I1/I2, os limites do axe, o UID 70 e o 408 fora da cota (`document_routes.py:139-141`) não mudaram.

## Tabela de cobertura (ASVS 5.0 N2)

| Requisito | Resultado | Evidência / motivo |
|---|---|---|
| V1 Codificação e sanitização: SQL parametrizado | Passou | SQLAlchemy Core com bind (`chat.py:285-333`, `database.py:42`); `text()` com parâmetros nomeados |
| V1 Saída para HTML/JS | Passou | React sem `dangerouslySetInnerHTML`/`innerHTML`/`eval` em `apps/web/src`; SSE com `json.dumps(ensure_ascii=True)` (`chat_routes.py`, `frame`) |
| V1 Injeção de comando/SSRF | Não se aplica | A API não monta comandos nem URLs com entrada do usuário; os scripts de backup validam nomes (T-033 R4) |
| V2 Validação de entrada | Passou | Pydantic com `extra='forbid'` (`app.py:36`); tamanho do token de sessão (`auth.py:189`) e do CSRF (`csrf.py:23`); `X-File-Name` em ASCII, com percent-encoding válido e UTF-8 estrito (`document_routes.py:118-124`); UUID (`document_routes.py:173-176`) |
| V2 Lógica de negócio e antiautomação | Passou | Cotas de chat, documentos, login e cadastro; locks `NOWAIT`; orçamento de Argon2 (`auth.py:35-52`) |
| V3.2 Interpretação de conteúdo | Passou | `nosniff` no Caddy e no Next |
| V3.3.1–3.3.4 Cookies | Passou | `__Host-`, `Secure` obrigatório (`config.py:96-97`), `HttpOnly`, `SameSite=Lax`, `Path=/` (`auth.py:172-178`) |
| V3.4.1 HSTS | Falhou | ASVS-05 |
| V3.4.3 CSP | Falhou | B11 (já registrado); as respostas JSON da API não têm CSP (informativo) |
| V3.4.4/3.4.5/3.4.6 nosniff, Referrer, frame-ancestors | Passou | `next.config.ts:12-22`; `Caddyfile:23` |
| V3.5 CSRF e origem | Passou | HMAC por sessão com comparação em tempo constante (`csrf.py`); `Sec-Fetch-Site`/`Origin` no login, no cadastro e em `/auth/csrf` (`browser.py`) |
| V3.7 Redirecionamento aberto | Passou | `sanitizeNextPath` com lista de prefixos permitidos (`client.ts:127-195`) |
| V4 API: Content-Type e métodos | Passou | `response_model` em todas as rotas; `/docs`, `/redoc` e `/openapi.json` fechados em produção (`compose API_DOCS_ENABLED=false`, `Caddyfile:31-32`) |
| V4 GraphQL/WebSocket | Não se aplica | Não são usados |
| V5.2.1 Tamanho de arquivo | Passou | Limite no Caddy (21 MiB), no `content-length` e no stream (`document_routes.py:112-145`) |
| V5.2.2 Tipo e conteúdo | Passou | `detectar_formato` por conteúdo (`document_routes.py:67`) |
| V5.2.3 Bomba de compressão | Passou | `LimitesDocx` com número de entradas, total e razão; o worker roda com RLIMIT |
| V5.3 Armazenamento e execução | Passou | Os bytes vão para o banco, sem caminho vindo do usuário; o nome é normalizado |
| V5.4 Download | Não se aplica | Não há rota de download |
| V6.2.1/6.2.5/6.2.9 Tamanho e composição | Passou | Mínimo de 12 e máximo de 1024, sem regras de composição |
| V6.2.2/6.2.3 Troca com a senha atual | Passou | `app.py:172-230` |
| V6.2.4/6.2.11/6.2.12 Lista de senhas comuns e vazadas | Falhou | ASVS-01 |
| V6.2.6/6.2.7 Campo password e colar | Passou | `type="password"` e `autoComplete` corretos; sem bloqueio de colar (`LoginForm.tsx`, `RegisterForm.tsx`, `ChangePasswordForm.tsx`) |
| V6.3.1 Força bruta | Passou | Por conta e por origem em HMAC (`limits.py`) |
| V6.3.2 Contas padrão | Passou | Não há usuários padrão nem semente |
| V6.3.3 MFA | Falhou | ASVS-02 |
| V6.3.4 Caminhos de autenticação consistentes | Passou | Um único login; papéis do Postgres separados |
| V6.4 Recuperação | Não se aplica | Não há recuperação de senha (ADR-0017 §11) |
| V7.2.1–7.2.4 Token de sessão | Passou | `token_urlsafe(32)`, guardado como SHA-256, novo a cada login (`auth.py:147-152`) |
| V7.3.1/7.3.2 Inatividade e vida absoluta | Passou | 1 h e 7 dias (`database.py:63-67`) |
| V7.4.1/7.4.2 Logout e conta inativa | Passou | `destroy_token`; `is_active` conferido a cada requisição |
| V7.4.3/7.5.2 Encerrar outras sessões | Falhou | ASVS-06 (só é possível pela troca de senha) |
| V7.5.1 Reautenticação | Passou | A troca de senha exige a senha atual |
| V8 Autorização por dono (IDOR) | Passou | Todas as leituras filtram `owner_id` (`chat.py:285-289`, `documentos.py:82-90`) |
| V9/V10 Tokens autocontidos e OAuth | Não se aplica | Sessão opaca; sem JWT nem OAuth |
| V11 Hash de senha | Passou | Argon2 pelo `PasswordHelper` do fastapi-users |
| V11 Aleatoriedade e HMAC | Passou | `secrets`; HMAC-SHA256 com segredos separados e de no mínimo 32 bytes (`config.py:85-88`) |
| V12.1/12.2 TLS externo | Passou | Caddy com ACME, h1/h2 e HSTS (ver 3.4.1) |
| V12.3 TLS interno | Falhou | ASVS-07 |
| V13.3 Segredos | Passou | Segredos obrigatórios via `${VAR:?}`, fora da imagem e do log (`repr=False`); arquivo externo 0600 (runbook) |
| V13.4 Exposição e configuração | Passou | Sem `Server`, sem docs, Caddy admin em localhost; contêineres `read_only`, `cap_drop ALL`, `no-new-privileges`; redes internas |
| V14.1/14.2 Classificação e minimização | Passou | Langfuse com `hide_inputs/outputs` (ADR-0005); dados ficam no Brasil (ADR-0019) |
| V14.2 Exclusão e retenção (LGPD) | Falhou | ASVS-04 |
| V14.2.1 Dados sensíveis na URL | Passou | Credenciais e CSRF vão no corpo ou no cabeçalho |
| V14.3 Cliente e cache | Passou | CSRF só em memória (`csrf.ts:3`); `no-store` nas respostas privadas |
| V14 Backups cifrados | Passou | `age`, 0700/0600 (T-033) |
| V15.2.1 Componentes vulneráveis | Falhou | ASVS-08 |
| V15 Arquitetura e isolamento | Passou | Ingestão em processo filho com RLIMIT; papéis Postgres de privilégio mínimo |
| V16.2/16.4 Formato e proteção dos logs | Passou | Logs sem dados pessoais (só a categoria da exceção); driver local com rotação |
| V16.3.1–16.3.3 Eventos de segurança | Falhou | ASVS-03 |
| V16.5 Erros genéricos | Passou | 503 genérico; `hide_parameters=True`; sem stack trace |
| V17 WebRTC | Não se aplica | Não é usado |

## O que revisei
- `apps/api/src/training_api/{app,auth,csrf,config,limits,browser,database,document_routes,chat_routes}.py`
- `packages/lineage/src/training_lineage/chat.py:269-333` e os filtros de dono em `documentos.py`
- `apps/web/next.config.ts`, `apps/web/src/api/client.ts`, os formulários de autenticação e uma busca por sinks no frontend
- `infra/Caddyfile`, `infra/compose.prod.yaml`
- Busca por varredura de dependências em `.github/workflows/ci.yml`
- ADR-0017, ADR-0019, ADR-0005
- A tarefa T-042 e `T-033/reavaliacao-seguranca-llm-r4.md`

Não refiz o fluxo interno do worker nem a filtragem por dono no Qdrant, que foram cobertos em T-028 e T-021; não vi sinal de regressão nos arquivos lidos.

**Dono das correções:** backend-api (ASVS-01, 03, 04, 06, 09), arquitetura com decisão do humano (02, 07), infra (05, 07, 08) e frontend (06). ASVS-01 (lista de senhas vazadas), ASVS-02 e ASVS-08 dependem de aprovação do humano para dependência ou ferramenta nova (regra 5).