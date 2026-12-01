# Interface — T-030 (`apps/web` com tipos gerados e telas de conta)

Define o contrato de interface, rotas, proxy, armazenamento de CSRF e módulos públicos da `apps/web` antes da implementação (gate G3).

## 1. Rotas da aplicação web (Next.js App Router)

Todas as telas são renderizadas em `pt-BR` (`<html lang="pt-BR">`), responsivas a partir de `360 px` sem rolagem horizontal e compatíveis com WCAG 2.2 AA (`WEB-ACS-001`).

| Rota | Acesso | Finalidade |
| --- | --- | --- |
| `/` | Público | Redireciona para `/documentos` se houver sessão válida (`GET /api/users/me` → 200), ou para `/entrar` caso contrário (401). |
| `/entrar` | Público (redireciona para `/documentos` se já autenticado) | Formulário de login (`E-mail`, `Senha`, botão `Entrar`, link `Criar conta` → `/cadastro`). |
| `/cadastro` | Público (redireciona para `/documentos` se já autenticado) | Formulário de cadastro (`E-mail`, `Senha`, `Confirmar senha`, botão `Criar conta`, link `Já tenho conta` → `/entrar`). |
| `/documentos` | Protegida (redireciona para `/entrar` se 401) | Área protegida inicial após o login. Na T-030 exibe cabeçalho autenticado com e-mail do usuário, navegação para `Documentos` (`/documentos`), `Trocar senha` (`/conta/senha`) e ação `Sair`. |
| `/conta/senha` | Protegida (redireciona para `/entrar` se 401) | Formulário de troca de senha (`Senha atual`, `Nova senha`, `Confirmar nova senha`, botão `Alterar senha`). |

## 2. Rewrite `/api/*` → `apps/api` (mesma origem)

- `apps/web/next.config.ts` configura `rewrites()` encaminhando `/api/:path*` para `${TRAINING_API_ORIGIN}/:path*` (padrão `http://127.0.0.1:8000`).
- O navegador faz todas as chamadas na mesma origem (`/api/auth/login`, `/api/auth/register`, `/api/auth/logout`, `/api/auth/change-password`, `/api/users/me`) com `credentials: "same-origin"`.
- O cookie `__Host-training_session` exige `Secure`, `HttpOnly`, `SameSite=Lax`, `Path=/`, sem `Domain` (ADR-0017). Em desenvolvimento e testes E2E, a aplicação web é acessada em `http://localhost:<porta>`, que navegadores modernos tratam como origem confiável (contexto seguro).
- A `apps/api` valida `Origin` contra `request.base_url` em `require_same_origin` (`apps/api/src/training_api/browser.py`). Por isso, o Uvicorn atrás do rewrite do Next.js deve rodar com `--proxy-headers --forwarded-allow-ips=127.0.0.1` (conforme `apps/api/README.md`), reconstruindo `request.base_url` com a autoridade pública (`localhost:<porta>`).

## 3. Fluxo de sessão e CSRF

- **Armazenamento do CSRF (`src/api/csrf.ts`)**: o `csrf_token` devolvido no corpo JSON de `POST /api/auth/login` é guardado **exclusivamente em memória da aba** (variável de módulo JS). Nunca é gravado em `localStorage`, `sessionStorage`, `IndexedDB` nem em cookie acessível por JavaScript.
- **Envio do CSRF (`src/api/client.ts`)**: o cliente `openapi-fetch` (tipado com `paths` de `src/api/schema.d.ts`) anexa automaticamente o cabeçalho `X-CSRF-Token` a toda requisição com método que altera estado (`POST`, `PUT`, `PATCH`, `DELETE`) quando há token em memória.
- **Limpeza do CSRF**: o token em memória é limpo imediatamente após `logout` bem-sucedido, após `change-password` bem-sucedido, ou ao receber `401` / `403` de sessão/CSRF inválido.
- **Recarregamento de aba**: se a aba for recarregada, o cookie `HttpOnly` continua válido (`GET /api/users/me` retorna 200), mas o token CSRF em memória não existe mais. Como a API não possui rota `GET` para reemitir CSRF, uma tentativa de ação mutável sem token em memória (ou resposta `403`) limpa o estado local e redireciona para `/entrar?sessao_expirada=1` pedindo novo login.

## 4. Fluxos de conta, mensagens e redirecionamentos

### Cadastro (`/cadastro` → `POST /api/auth/register`)
- Corpo JSON: `{ email, password }`.
- Validação local antes do envio: e-mail preenchido, senha com mínimo de 12 caracteres, confirmação igual à senha.
- `201`: redireciona para `/entrar?cadastrado=1`, exibindo aviso de conta criada.
- `400` (`REGISTER_USER_ALREADY_EXISTS`): exibe `"Não foi possível concluir o cadastro com este e-mail."`.
- `400` (`REGISTER_INVALID_PASSWORD`): exibe o motivo (`reason`) retornado pela API como texto puro.
- `429`: exibe `"Muitas tentativas. Tente novamente mais tarde."`.

### Entrada (`/entrar` → `POST /api/auth/login`)
- Corpo `application/x-www-form-urlencoded`: `username=<email>&password=<senha>`.
- `200`: guarda `csrf_token` em memória e redireciona para `/documentos` (ou para o caminho relativo seguro indicado em `?proximo=`, rejeitando URLs absolutas ou `//`).
- `400` (`LOGIN_BAD_CREDENTIALS`): exibe **exatamente a mesma mensagem** para e-mail inexistente e senha incorreta: `"E-mail ou senha inválidos."` (`WEB-CTA-001`, ADR-0017).
- `429`: exibe `"Muitas tentativas. Tente novamente mais tarde."`, sem revelar se a conta existe.
- `503` ou falha de rede: exibe `"Serviço temporariamente indisponível. Tente novamente em instantes."`.

### Saída (botão `Sair` → `POST /api/auth/logout`)
- Envia cookie + `X-CSRF-Token`.
- `204` (ou `401`): limpa CSRF em memória e redireciona para `/entrar`.
- Rotas protegidas (`/documentos`, `/conta/senha`) acessadas após sair recebem `401` de `GET /api/users/me` e redirecionam para `/entrar`.

### Troca de senha (`/conta/senha` → `POST /api/auth/change-password`)
- Corpo JSON: `{ current_password, new_password }` com cookie + `X-CSRF-Token`.
- Validação local antes do envio: nova senha com mínimo de 12 caracteres e confirmação igual à nova senha.
- `204`: a API revoga todas as sessões da conta (inclusive a atual); o front limpa o CSRF em memória e redireciona para `/entrar?senha_alterada=1` com aviso de sucesso.
- `400` (`INVALID_CURRENT_PASSWORD`): exibe `"Senha atual incorreta."`.
- `400` (`REGISTER_INVALID_PASSWORD`): exibe o motivo (`reason`) retornado pela API como texto puro.
- `401` / `403`: limpa CSRF e redireciona para `/entrar?sessao_expirada=1`.
- `429`: exibe `"Muitas tentativas. Tente novamente mais tarde."`.

## 5. Tipos gerados e texto puro

- `apps/web/openapi.json`: exportado da `apps/api` via `npm run openapi:export` (`scripts/export-openapi.mjs`).
- `apps/web/src/api/schema.d.ts`: gerado por `openapi-typescript` via `npm run openapi:types`. Nenhum tipo de contrato da API é escrito à mão (`WEB-TIP-001`).
- Todo conteúdo vindo da API é renderizado como texto puro do React (`textContent`), sem `dangerouslySetInnerHTML`, `innerHTML` ou renderizador HTML/markdown (`WEB-TXT-001`, ADR-0018).
- ESLint proíbe `dangerouslySetInnerHTML` em todo o código de `apps/web`.

## 6. Módulos de UI testados em componente (`apps/web/tests/`)

- `src/api/csrf.ts`: `getCsrfToken`, `setCsrfToken`, `clearCsrfToken`
- `src/api/client.ts`: `createApiClient`, `apiClient`
- `src/components/auth/LoginForm.tsx`: `LoginForm`
- `src/components/auth/RegisterForm.tsx`: `RegisterForm`
- `src/components/auth/ChangePasswordForm.tsx`: `ChangePasswordForm`
- `src/components/auth/AccountHeader.tsx`: `AccountHeader`
