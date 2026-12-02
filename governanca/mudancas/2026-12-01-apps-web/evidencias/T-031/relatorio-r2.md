# Relatório R2 — T-031 (correções das revisões seguranca-llm e openai)

## 1. Correções implementadas

- **F1 (CSRF após F5 e 401 vs 403)** — `apps/web/src/components/documents/DocumentsPanel.tsx` e `apps/web/src/components/chat/ChatPanel.tsx`:
  - Ambos chamam `await ensureCsrfToken()` (`src/api/client.ts`) antes de emitir `POST /api/documents` e `POST /api/chat`.
  - Se a recuperação de CSRF falhar (`null`), **nenhuma mutação é enviada sem token**; exibe alerta local (com `Reenviar` no chat), sem redirecionar como sessão expirada.
  - Em `403`, tenta `await refreshCsrfToken()` uma vez e repete o POST; se persistir `403`, exibe erro local mantendo os dados do usuário (sem redirecionar para `/entrar?sessao_expirada=1`). Somente `401` limpa o CSRF e redireciona para `/entrar?sessao_expirada=1`.
- **F2 (`AbortController` no SSE e no polling)** — `apps/web/src/api/sse.ts`, `apps/web/src/components/chat/ChatPanel.tsx`, `apps/web/src/components/documents/DocumentsPanel.tsx`:
  - `readChatSseStream` aceita `signal?: AbortSignal`, cancela o `reader` ao receber `abort` e sempre libera o lock no `finally`.
  - `ChatPanel` controla o turno ativo com `AbortController`, abortando ao desmontar a tela e ao clicar em `Nova conversa`, sem gerar alerta falso nem atualizar estado desmontado.
  - `DocumentsPanel` passa `AbortController` (`signal`) no carregamento inicial e em cada ciclo do polling de 3 s, abortando no cleanup/unmount.
- **F3 (`event: final` terminal sem esperar EOF)** — `apps/web/src/api/sse.ts`:
  - O primeiro `event: final` válido encerra a leitura imediatamente, cancela o leitor de forma controlada e retorna `ChatResponse`, sem aguardar EOF, sem sobrescrever por um segundo `final` e sem descartar a resposta diante de erro de transporte posterior.
- **Complemento `WEB-ACS-001` (estados dinâmicos)** — `apps/web/e2e-estudo/acessibilidade-estados-dinamicos.spec.ts`:
  - Audita com axe (WCAG 2.2 A/AA) e largura `360 px` (sem rolagem horizontal): `/documentos` com lista populada (`pronto` + `recusado` com motivo simples) e erro de validação no cliente; `/chat` com flashcard virado, questão respondida/corrigida com explicação, painel de fontes aberto e alerta de erro com botão `Reenviar`.

## 2. Alteração autorizada em caso G3 e novos testes de regressão

- **Alteração autorizada (`msg_7fcb95ec7cdf`)**: adicionado apenas `csrf.setCsrfToken("csrf-chat-teste")` nos 2 blocos de `ChatPanel` em `apps/web/tests/chat-componentes.test.tsx` que representam sessão com token já carregado, sem alterar asserções; diff e hashes antigo/novo salvos em `evidencias/T-031/alteracao-caso-csrf.txt`.
- **Novos arquivos de regressão**:
  - `apps/web/tests/regressao-t031-csrf.test.tsx` (5 testes: recuperação pós-F5 em documentos e chat, 403 persistente sem logout, 401 com logout, falha de `/auth/csrf` sem emitir POST).
  - `apps/web/tests/regressao-t031-sse-abort.test.tsx` (5 testes: abort no unmount do chat, abort em `Nova conversa`, abort no polling de documentos, `event: final` sem EOF, primeiro `final` preservado com chunks fragmentados e erro posterior).
  - `apps/web/e2e-estudo/acessibilidade-estados-dinamicos.spec.ts` (1 teste E2E cobrindo estados dinâmicos em `/documentos` e `/chat`).
- **Nota sobre a falha observada em `regressao-t031-sse-abort.test.tsx:279` (`msg_4f2ff7309026`)**: na primeira escrita do teste novo, `controller.error(...)` era chamado sincronamente dentro de `start()`, colocando o `ReadableStream` em estado `errored` antes da primeira leitura. Corrigido no próprio teste novo usando `pull(controller)` para entregar os chunks fragmentados e só então injetar erro de transporte após o `final`, mantendo todas as asserções intactas.

## 3. Coordenação

Não foram editados `src/api/client.ts`, `next.config.ts`, `src/app/api/[...path]/route.ts`, `src/components/auth/*`, `package.json`, frontmatter, `apps/api`, pacotes Python ou `infra/`.

## 4. Evidências R2

| Verificação | Status | Arquivo | Resultado |
| --- | --- | --- | --- |
| ESLint (`npm run lint`) | Passou | `evidencias/T-031/lint-r2.txt` | Exit 0 (0 erros, 0 avisos) |
| Vitest (`npm test`) | Passou | `evidencias/T-031/vitest-r2.txt` | 8 arquivos, 51/51 testes passaram |
| Build (`npm run build`) | Passou | `evidencias/T-031/build-r2.txt` | `check-openapi.mjs`, `next build` e `tsc` OK |
| Playwright estudo (API + worker + Postgres + Qdrant + Gemini reais) | Passou | `evidencias/T-031/e2e-r2.txt` | 6/6 testes passaram (`2.4m`, incluindo estados dinâmicos axe/360 px) |
| Hashes dos casos (13 congelados + 3 novos de regressão) | Passou | `evidencias/T-031/casos-intactos-r2.txt` | Registrados |
| Validador de governança | Passou | `evidencias/T-031/validador-r2.txt` | `governança OK: 10 mudança(s), 38 tarefa(s), 48 requisito(s) na spec viva` |
