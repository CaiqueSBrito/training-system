Revisor: subagente `security-reviewer` (papel `seguranca-llm`), somente leitura, commit 62944cd, 2026-12-02.

## Revisão seguranca-llm, T-031 (/documentos e /chat): **Passou**

Não encontrei nenhuma vulnerabilidade com caminho de execução crível. Há uma observação funcional sobre CSRF, que não é falha de segurança e não muda o veredito.

### Resultado por item pedido

| Item | Status | Evidência |
|---|---|---|
| XSS por conteúdo do LLM | Passou | Tudo entra no DOM como texto do React: `card.front`/`back` (FlashcardCard.tsx), `stem`, `options`, `explanation` (QuestionCard.tsx), `citation.evidence` (ItemSources.tsx:102), `resp.mensagem` e os rótulos de progresso (ChatPanel.tsx). O grep em `apps/web/src` não acha `dangerouslySetInnerHTML`, `innerHTML` nem `href=`/`src=` dinâmicos. Não há renderizador de markdown. Está de acordo com o item 3 da ADR-0018. |
| XSS por nome de arquivo | Passou | `doc.nome_arquivo` aparece como texto em DocumentsPanel.tsx:310. No envio, o nome vai por `encodeURIComponent` no `X-File-Name` (DocumentsPanel.tsx:177), então não há injeção de cabeçalho. |
| `javascript:` em links de fonte | Não se aplica | ItemSources não cria links. Mostra `document_id`, página, seção e evidência só como texto. Os únicos `Link` são fixos (`/chat`, `/documentos`). |
| Prompt injection refletida na UI | Passou | O texto do LLM não controla atributo, URL, classe CSS nem navegação. O pior caso é texto enganoso dentro do card, que fica do lado do servidor (E11/juízes). A CSP de produção bloqueia scripts e conexões de fora (`script-src 'self' 'unsafe-inline'`, `connect-src 'self'`, `object-src 'none'`, `frame-ancestors 'none'`, em next.config.ts). |
| SSE fora de ordem ou de outro turno | Passou, risco residual baixo | Cada turno usa o próprio `fetch`, e os eventos ficam ligados ao `turnId` pela closure (ChatPanel.tsx:112-136). Não há canal compartilhado, então eventos de outro turno não se misturam. Os quadros só chegam pela resposta do mesmo POST, sem injeção de terceiros. Não há validação de schema nem de `sequence`, e se vierem vários `final`, vale o último (sse.ts:66-70). Isso não é explorável porque só o servidor controla o stream, e o `ensure_ascii` do item 5 da ADR-0018 impede injeção de quadros. JSON inválido lança erro e vira estado de erro. |
| Vazamento de estado entre sessões ou usuários | Passou | Turnos, documentos e linhagem ficam só em `useState` do componente e somem quando ele é desmontado. "Nova conversa" gera um `session_id` novo e limpa os turnos. O token CSRF fica só na memória do módulo (csrf.ts). Em 401/403 o token é apagado e o usuário vai para `/entrar`. |
| CSRF em POST /chat e POST /documents | Passou | O cliente manda `X-CSRF-Token` (ChatPanel.tsx:76-79, DocumentsPanel.tsx:178-181). O servidor exige o token: `Depends(require_csrf)` em chat_routes.py `/chat` e em document_routes.py:99, com comparação em tempo constante (csrf.py). |
| Envio de arquivo sem limite no cliente | Passou | `validateDocumentFile` verifica extensão, tamanho zero e o máximo de 20 MiB (documentReasons.ts:49-60). A checagem roda ao trocar de arquivo (DocumentsPanel.tsx:144) e de novo no submit (DocumentsPanel.tsx:165). O proxy também corta acima de 21 MiB, pelo Content-Length e pela contagem do stream (`app/api/[...path]/route.ts`). |
| IDOR pelos links de linhagem | Passou | O `item_id` vem do próprio `final` e passa por `encodeURIComponent` (ItemSources.tsx:46). No servidor, `/lineage/items/{item_id}` usa `current_owner_id` e `get_item_lineage(owner, item_id)` (chat_routes.py:229-234). Item de outro dono responde 404. |
| Conteúdo sensível em localStorage | Passou | O grep não acha `localStorage`, `sessionStorage` nem `indexedDB` em `apps/web/src`. O token CSRF fica só em memória (csrf.ts:1-6). As respostas de lista e de linhagem usam `cache: "no-store"`. |

### Observação funcional (não é segurança, falha fechada)

**O token CSRF não é recarregado depois de um F5 em /chat ou /documentos.**
- **Onde:** ChatPanel.tsx:76-79 e DocumentsPanel.tsx:178-181, mais ProtectedShell.tsx:27.
- **O que acontece:**
  - Os dois painéis chamam `fetch` direto, sem o middleware do `apiClient` que chama `ensureCsrfToken`. Só mandam o cabeçalho se `getCsrfToken()` já tiver um valor.
  - O `ProtectedShell` não recarrega o token. Depois de recarregar a página, o token em memória fica `null`.
  - Assim, o primeiro POST sai sem `X-CSRF-Token` e o servidor responde 403. O cliente trata isso como sessão expirada (ChatPanel.tsx:93, DocumentsPanel.tsx:190) e manda para `/entrar?sessao_expirada=1`.
  - Com `sessao_expirada=1`, o `PublicOnlyShell` não redireciona de volta, então o usuário precisa fazer login de novo e perde a mensagem digitada.
- **Por que não é falha de segurança:** a falha é fechada e o servidor bloqueia o pedido.
- **Correção sugerida:** chamar `await ensureCsrfToken()` antes do `fetch` nos dois painéis, como o middleware do `client.ts` já faz.

### Arquivos revisados
- `apps/web/src/components/chat/ChatPanel.tsx`, `FlashcardCard.tsx`, `QuestionCard.tsx`, `ItemSources.tsx`
- `apps/web/src/components/documents/DocumentsPanel.tsx`
- `apps/web/src/api/sse.ts`, `documentReasons.ts`, `client.ts`, `csrf.ts`
- `apps/web/src/components/auth/ProtectedShell.tsx`, `PublicOnlyShell.tsx`
- `apps/web/src/app/chat/page.tsx`, `apps/web/src/app/documentos/page.tsx`, `apps/web/src/app/api/[...path]/route.ts`
- `apps/web/next.config.ts`
- `docs/adr/0018-saida-texto-puro.md`
- Controles do servidor conferidos: `apps/api/src/training_api/chat_routes.py:190-244`, mais os greps de `require_csrf` e `current_owner_id` em `chat_routes.py`, `document_routes.py` e `csrf.py`

Não li `.env`, não rodei testes nem payloads e não editei nada.