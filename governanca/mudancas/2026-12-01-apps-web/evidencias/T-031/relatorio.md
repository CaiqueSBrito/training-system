# Relatório — T-031 (telas de documentos e de chat de estudo)

## 1. Resumo da entrega

Implementadas as telas `/documentos` e `/chat` em `apps/web`, consumindo os contratos gerados do OpenAPI (`src/api/schema.d.ts`) e renderizando todo conteúdo vindo da API exclusivamente como texto do React (ADR-0018 / OWASP LLM05):

- `apps/web/src/api/documentReasons.ts`: validação no cliente (`20 MiB` e extensões `.pdf`, `.docx`, `.md`, `.markdown`), formatação de estados e tradução de `MotivoPedido` e `MotivoRecusaEnvio` para linguagem simples em `pt-BR`.
- `apps/web/src/api/sse.ts`: leitor incremental de stream SSE (`fetch` + `ReadableStream` + `TextDecoder`), ignorando comentários keepalive, emitindo `event: progress` em ordem e resolvendo o único `event: final` (`ChatResponse`) ou sinalizando interrupção de conexão.
- `apps/web/src/components/documents/DocumentsPanel.tsx` e `apps/web/src/app/documentos/page.tsx`: envio bruto (`POST /api/documents` com `X-File-Name` percent-encoded e `X-CSRF-Token`), lista via `apiClient.GET("/documents")` com polling automático a cada 3 s enquanto houver pedido `pendente` ou `processando` (encerrando nos estados terminais), motivos em linguagem simples e link direto para `/chat`.
- `apps/web/src/components/chat/ChatPanel.tsx`, `FlashcardCard.tsx`, `QuestionCard.tsx`, `ItemSources.tsx` e `apps/web/src/app/chat/page.tsx`: sessão com `Nova conversa`, envio via `fetch` SSE, rótulos de progresso em ordem substituídos pelo resultado final, flashcards com frente/verso, questões com correção e explicação, fontes por item via `GET /api/lineage/items/{item_id}` (suportando o envelope real `{ lineage, spans }` e fallback direto `ItemLineage`), mensagens de recusa/fora de escopo/conteúdo insuficiente/erro sem itens e botão `Reenviar` após conexão interrompida.
- `apps/web/src/app/globals.css`: estilos responsivos (`>= 360 px` sem rolagem horizontal) e contraste WCAG 2.2 AA, incluindo `textarea:focus-visible`.
- `apps/web/openapi.json` e `apps/web/src/api/schema.d.ts`: regenerados com `npm run openapi:generate` após atualização paralela da `apps/api` (inclusão de `/auth/csrf` e respostas 408/503).

## 2. Alteração autorizada em caso G3

- Autorização registrada em `msg_c1e242419ed7` (por delegação do humano): ajuste pontual de estreitamento de tipo na linha 357 de `apps/web/tests/chat-componentes.test.tsx` (`TS18048: 'req' is possibly 'undefined'`), sem alteração de asserção funcional. Diff e hashes antigo/novo salvos em `evidencias/T-031/alteracao-caso-tipo.txt`.
- Todos os demais 5 casos da T-031 e os 7 casos congelados da T-030 não foram editados; hashes conferidos em `evidencias/T-031/casos-intactos.txt`.

## 3. Coordenação com T-030 e T-037

Respeitado o bloqueio de edição nos arquivos da T-030 (`src/app/api/[...path]/route.ts`, `next.config.ts`, `src/api/client.ts`, `src/api/csrf.ts`, `src/components/auth/*`, `package.json`):

1. **Link de navegação no cabeçalho (`AccountHeader.tsx`)**: como `src/components/auth/*` está em edição pela T-030, o link para `/chat` foi colocado em `DocumentsPanel` (`Ir para o chat`) e o retorno para `/documentos` em `ChatPanel`. Após a conclusão da T-030, recomenda-se adicionar o link `Chat` (`/chat`) também em `AccountHeader.tsx`.
2. **Recuperação automática de CSRF em uploads e chat (`T-037`)**: `DocumentsPanel` (`POST /api/documents`) e `ChatPanel` (`POST /api/chat`) anexam `X-CSRF-Token` a partir de `getCsrfToken()` (sem depender de `GET /auth/csrf` nos testes). Após o fechamento da T-030/T-037, ambos podem chamar `ensureCsrfToken()` de `src/api/client.ts` para recuperar o token automaticamente após recarregamento da aba.
3. **Variáveis de ambiente no E2E**: com a introdução concorrente de `API_CSRF_SECRET` em `apps/api` (T-037) e `TRAINING_PUBLIC_ORIGIN` no proxy `route.ts` (T-030), a suíte Playwright de estudo foi executada passando `API_CSRF_SECRET` descartável e `TRAINING_PUBLIC_ORIGIN=http://localhost:3101` no ambiente, sem editar o roteiro congelado `e2e-estudo/run_e2e_estudo.py`.

## 4. Evidências e status por requisito

| Verificação | Status | Arquivo de evidência | Resultado |
| --- | --- | --- | --- |
| ESLint (`npm run lint`) | Passou | `evidencias/T-031/lint.txt` | Exit 0 (sem erros nem avisos; `dangerouslySetInnerHTML`/`innerHTML` proibidos) |
| Vitest (`npm run test`) | Passou | `evidencias/T-031/vitest.txt` | 6 arquivos, 40 testes passaram (incluindo 6 de `documentos-componentes` e 10 de `chat-componentes`) |
| Build (`npm run build`) | Passou | `evidencias/T-031/build.txt` | `check-openapi.mjs` OK, `next build` e `tsc` OK |
| Playwright estudo (API + worker + Qdrant + Postgres + Gemini reais) | Passou | `evidencias/T-031/e2e.txt` | 5/5 testes passaram (`1.2m`) com `--output=test-results-estudo` para evitar colisão com `test-results/` da execução paralela da T-030 |
| Hashes dos 13 casos | Passou | `evidencias/T-031/casos-intactos.txt` | 7 casos da T-030 + 6 casos da T-031 registrados |
| Validador de governança | Passou | `evidencias/T-031/validador.txt` | `governança OK: 10 mudança(s), 38 tarefa(s), 48 requisito(s) na spec viva` |

### Status por requisito da T-031

| Requisito | Status | Provas |
| --- | --- | --- |
| `WEB-DOC-001` | Passou | `vitest.txt` (`documentos-componentes.test.tsx`), `e2e.txt` (`documentos-chat.spec.ts` com worker real) |
| `WEB-CHT-001` | Passou | `vitest.txt` (`chat-componentes.test.tsx`), `e2e.txt` (`documentos-chat.spec.ts` SSE + recusa E1 + reenvio) |
| `WEB-ITM-001` | Passou | `vitest.txt` (`chat-componentes.test.tsx`: flashcard, questão com correção/explicação, fontes via linhagem), `e2e.txt` |
| `WEB-TXT-001` | Passou | `lint.txt`, `vitest.txt` (`texto-puro.test.tsx`, `documentos-componentes.test.tsx`, `chat-componentes.test.tsx`), `e2e.txt` (payload `<img src=x onerror=...>` literal no Chromium) |
| `WEB-ACS-001` | Passou | `e2e.txt` (`acessibilidade-estudo.spec.ts`: `pt-BR`, 0 violações axe WCAG 2.2 A/AA e 0 rolagem horizontal em 360 px em `/documentos` e `/chat`) |

Nota de execução: na primeira tentativa de E2E após definir `TRAINING_PUBLIC_ORIGIN`, 4/5 testes passaram e o 4º concluiu todas as asserções funcionais, mas falhou no `browserContext.close` por `ENOENT` em `test-results/` devido à execução paralela do Playwright da T-030 apagando o mesmo diretório; a execução com `--output=test-results-estudo` isolou os artefatos e passou 5/5. Todos os containers Qdrant e bancos Postgres descartáveis foram removidos ao final. Sem commit, sem edição de frontmatter, `apps/api`, pacotes Python ou `infra/`.
