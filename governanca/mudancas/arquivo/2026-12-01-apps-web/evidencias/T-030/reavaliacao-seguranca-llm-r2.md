Revisor: subagente `security-reviewer` (papel `seguranca-llm`), somente leitura, commit d31d831, 2026-12-02.

# Reavaliação de segurança da T-030 R2 em `apps/web`

**Veredito: Falhou.** S1, S2, S4, o tratamento hop-by-hop e os cabeçalhos de segurança estão corrigidos. **A correção da S3 continua contornável**, ainda permite redirecionamento aberto após o login e por isso reprova a rodada.

Tudo abaixo vem de leitura estática. Não executei testes nem payloads, não fiz chamadas de rede e não li `.env`. Os impactos marcados **[INFERENCE]** foram deduzidos do código, não reproduzidos.

## Achados

### R2-S3 — Médio: redirecionamento aberto continua possível pela normalização de pontos

**Local:**
- `apps/web/src/api/client.ts:123-130`: a validação olha só o texto de entrada.
- `apps/web/src/api/client.ts:138-145`: o valor devolvido é o `pathname` já normalizado, sem nova checagem de `//`.
- `apps/web/src/components/auth/LoginForm.tsx:66-67`: esse valor vai direto para `router.replace(destino)`.

**Como acontece:**
1. O link de login traz `proximo=%2F.%2F%2Fatacante.example`, que vira `/.//atacante.example`.
2. Esse texto passa por todas as checagens: começa com `/`, não começa com `//`, não tem `\` nem caracteres de controle.
3. `new URL("/.//atacante.example", origem)` remove o segmento `.` pela regra WHATWG. A origem continua igual, então a checagem da linha 139 passa, mas `resolved.pathname === "//atacante.example"`.
4. A função devolve `//atacante.example`, um endereço relativo ao protocolo.
5. Em `router.replace`, o Next resolve isso com `new URL(href, location.href)`. `isExternalURL` (`node_modules/next/dist/client/components/app-router-utils.js:25`) identifica origem externa e o roteador faz navegação completa.

O mesmo vale para `/..//atacante.example` e `/a/..//atacante.example`.

**Risco:** [INFERENCE] um link de entrada legítimo leva o usuário a um domínio do atacante logo depois de autenticar, o que favorece phishing. É o mesmo impacto da S3 original.

**Testes:** não cobrem o caso. `tests/regressao-t030.test.tsx:75-81` e `e2e/regressao-t030.spec.ts:81` usam apenas `/\`, `//`, URLs absolutas e caracteres de controle.

**Correção:** depois de resolver, rejeitar quando `resolved.pathname` começar com `//`. Melhor ainda: aceitar só destinos de uma lista de rotas internas, por exemplo prefixos `/documentos` e `/conta/`. Incluir `/.//x` e `/..//x` nos testes de regressão.

## Pontos conferidos

| Item | Resultado | Evidência |
|---|---|---|
| **S1: limite do corpo** | **Passou** | `route.ts:98-107`: `Content-Length` não numérico retorna `400`; acima do teto retorna `413`, antes de abrir conexão. `route.ts:228-264`: o corpo segue em fluxo por `getReader()`, com bytes contados e `413` em `:242-246`. Não há `arrayBuffer()`. A escrita respeita `drain`. |
| **S2: Host e X-Forwarded** | **Passou** | `route.ts:117-128`: descarta `host`, `forwarded`, `x-real-ip` e todo `x-forwarded-*`. `route.ts:135-136`: `Host` e `X-Forwarded-Proto` vêm só de `TRAINING_PUBLIC_ORIGIN`, aceito apenas com protocolo http/https (`:27-33`). `X-Forwarded-For` não é recriado, então nada vindo do cliente chega ao Uvicorn. |
| **Hop-by-hop por `Connection`** | **Passou** | Requisição: `route.ts:114` e `:121`. Resposta: `route.ts:165` e `:172`. |
| **S4: Sair só após revogação** | **Passou** | `AccountHeader.tsx:26`: só limpa o CSRF e navega após resposta `2xx` ou `401`. Nos demais casos mostra "Sua sessão continua aberta". Na API, `/auth/logout` exige CSRF e destrói o token (`apps/api/src/training_api/app.py:164-170`). |
| **Recuperação do CSRF** | **Passou** | `client.ts:32-71`: GET `/auth/csrf` com `credentials: same-origin` e `cache: no-store`, guardando o token só no módulo `csrf.ts`, sem persistir no navegador. O middleware em `client.ts:73-85` chama a recuperação para métodos mutáveis fora de login e cadastro. Na API, o endpoint exige sessão e `require_same_origin` e responde `no-store` (`app.py:149-156`, `document_routes.py:38`). Não há CORS, então outro site não consegue ler o token. |
| **Laço em `PublicOnlyShell`** | **Passou** | `PublicOnlyShell.tsx:14-19` e `:31-34`: não redireciona com `sessao_expirada=1` nem sem CSRF recuperável. |
| **CSP e cabeçalhos** | **Passou** | `next.config.ts:7-25`: em produção, `script-src 'self' 'unsafe-inline'`, sem `'unsafe-eval'`, que fica só no desenvolvimento (`:9`). Há `frame-ancestors 'none'`, `object-src 'none'`, `base-uri 'self'`, `form-action 'self'`, `X-Frame-Options: DENY`, `Referrer-Policy` e `nosniff`. O `headers()` é avaliado no build, com `NODE_ENV=production`. O `'unsafe-inline'` em scripts continua necessário para o Next sem nonce e enfraquece a CSP contra XSS; anotado como endurecimento futuro, não como reprovação. |

## Observações que não bloqueiam

1. **Reescrita `fallback` sem tratamento:** `next.config.ts:38-43` ainda reescreve `/api/:path*` para a API. O catch-all exige ao menos um segmento, então só `/api` cai nessa reescrita. Ela usa o proxy interno do Next (`proxy-request.js:30-40`), que repassa os cabeçalhos do cliente sem os tratamentos e o limite de corpo da rota. [INFERENCE] só alcança a raiz da API, que não tem limite por origem, então não há exploração concreta. Sugiro remover a reescrita, já que a rota proxy cobre o caso.

2. **Limite por origem compartilhado no proxy do Next:** como `X-Forwarded-For` não é recriado, todas as requisições que passam pelo Next chegam à API como vindas de 127.0.0.1. Lá, `request.client.host` é a chave do limite (`limits.py:25`), então os clientes dividem o mesmo orçamento de login e cadastro. Isso só vale em desenvolvimento e E2E: a ADR-0019 manda `/api/*` direto pelo Caddy em produção. Ressalva: o `Caddyfile` ainda não existe no repositório; os testes em `infra/tests` o esperam.

3. **Espera por `drain` sem saída:** em `route.ts:254`, a espera por `drain` não reage a `close` ou `error` da conexão com a API. Se ela cair no meio do envio, a leitura do corpo fica parada até ser coletada pelo GC. Não identifiquei exaustão explorável; sugiro esperar por `drain` ou `close`.

4. **Troca de senha trata `403` como sessão expirada:** em `ChangePasswordForm.tsx:54-57`, um `403` (CSRF ou origem recusados) também redireciona para `/entrar?sessao_expirada=1` e limpa o CSRF, mas a sessão continua válida no servidor. A mensagem fica imprecisa e um novo login cria uma segunda sessão. Não é regressão da S4.

## O que foi revisado

- `apps/web/src/app/api/[...path]/route.ts`, por inteiro.
- `apps/web/next.config.ts`.
- `apps/web/src/api/client.ts` e `apps/web/src/api/csrf.ts`.
- Todos os componentes em `apps/web/src/components/auth/`: AccountHeader, PublicOnlyShell, LoginForm, ProtectedShell, ChangePasswordForm e RegisterForm.
- Na API, os controles correspondentes: `app.py` (login, `/auth/csrf`, logout, troca de senha), `csrf.py`, `browser.py`, `limits.py` e `document_routes.py`.
- No Next instalado, o roteamento externo (`app-router-utils.js`, `app-router-instance.js`) e a reescrita externa (`proxy-request.js`).
- A cobertura de redirecionamento em `tests/regressao-t030.test.tsx` e `e2e/regressao-t030.spec.ts`.

**Para o aceite falta corrigir a R2-S3** e acrescentar os casos `/.//x` e `/..//x` aos testes de regressão.