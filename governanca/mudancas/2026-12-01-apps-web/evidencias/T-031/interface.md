# Interface — T-031 (telas de documentos e de chat de estudo)

Define o contrato de interface, rotas, módulos públicos e casos propostos antes da implementação (gate G3).

## 1. Conferência do OpenAPI e tipos gerados (`WEB-TIP-001`)

- Comando executado em `apps/web`: `npm run openapi:generate` (`openapi:export` + `openapi:types`).
- Resultado: `apps/web/openapi.json` e `apps/web/src/api/schema.d.ts` já estavam sincronizados com as rotas de documentos (`/documents`, `/documents/{pedido_id}`), chat (`/chat`) e linhagem (`/lineage/items/{item_id}`, `/lineage/turns/{chat_turn_id}`) publicadas pela `apps/api` (diff vazio).
- Nenhum tipo de contrato da API é escrito à mão: todos os componentes e testes consomem `components["schemas"][...]` de `src/api/schema.d.ts`.
- Observação de transporte em `GET /lineage/items/{item_id}`: o OpenAPI declara o corpo 200 como `ItemLineage`, enquanto o handler da `apps/api` retorna `{ lineage: ItemLineage, spans: Record<string, ResolvedSpan[]> }`. O adaptador do front lê `data.lineage` quando presente (e aceita `ItemLineage` direto como fallback tipado), sem alterar `apps/api`.

## 2. Navegação e rotas protegidas

Todas as telas mantêm `<html lang="pt-BR">`, largura mínima de `360 px` sem rolagem horizontal e conformidade WCAG 2.2 AA (`WEB-ACS-001`).

| Rota | Acesso | Finalidade |
| --- | --- | --- |
| `/documentos` | Protegida (`ProtectedShell`) | Envio de documentos (PDF, DOCX, Markdown) com validação no cliente e lista de pedidos com atualização periódica a cada 3 s. |
| `/chat` | Protegida (`ProtectedShell`) | Chat de estudo com sessão, envio por `fetch` + SSE, progresso por etapa, flashcards, questionários com correção e fontes via linhagem. |

- `AccountHeader` passa a incluir o link de navegação `Chat` (`/chat`) ao lado de `Documentos` (`/documentos`), `Trocar senha` (`/conta/senha`) e do botão `Sair`.

## 3. Tela `/documentos` (`WEB-DOC-001`)

### 3.1 Envio de arquivo e validação no cliente
- Limite máximo: `20 MiB` (`20 * 1024 * 1024 = 20_971_520` bytes).
- Extensões aceitas (insensível a maiúsculas/minúsculas): `.pdf`, `.docx`, `.md`, `.markdown`.
- Antes de chamar a API, o cliente valida:
  - arquivo selecionado com tamanho `> 20 MiB` → recusa local em `role="alert"` (`"O arquivo excede o limite de 20 MiB."`), sem disparar `POST /api/documents`;
  - extensão fora da lista aceita → recusa local em `role="alert"` (`"Formato não aceito. Envie um arquivo PDF, DOCX ou Markdown (.pdf, .docx, .md)."`), sem disparar `POST /api/documents`;
  - arquivo vazio (`0` bytes) → recusa local sem chamar a API.
- Envio válido: `POST /api/documents` com:
  - corpo bruto (o próprio `File`, sem `multipart/form-data`);
  - cabeçalho `X-File-Name: encodeURIComponent(file.name)`;
  - cabeçalho `X-CSRF-Token` vindo da memória (`getCsrfToken()`);
  - `credentials: "same-origin"`.
- Respostas do envio:
  - `202` (`DocumentoPedido`): insere/atualiza o pedido no topo da lista (estado `pendente`), limpa o campo de arquivo e garante o polling ativo;
  - `400`, `413`, `415`, `429` (`RecusaEnvio`): traduz `motivo` para mensagem em linguagem simples em `role="alert"`;
  - `401` / `403`: limpa o token CSRF em memória e redireciona para `/entrar?sessao_expirada=1`;
  - `503` ou erro de rede: exibe mensagem amigável sem travar o formulário.

### 3.2 Lista de pedidos, polling e motivos em linguagem simples
- Carregamento inicial: `GET /api/documents` (`ListaDocumentos`, `cache: "no-store"`).
- Cada pedido exibe: `nome_arquivo` (texto puro), formato, tamanho legível, estado (`Pendente`, `Processando`, `Pronto`, `Recusado`, `Falhou`) e, quando `recusado` ou `falhou`, o `motivo` traduzido em linguagem simples.
- **Polling**: enquanto existir ao menos um pedido com `estado === "pendente"` ou `estado === "processando"`, o painel refaz `GET /api/documents` a cada `3000 ms` (`3 s`). Assim que todos os pedidos estiverem em estado terminal (`pronto`, `recusado` ou `falhou`), o intervalo é encerrado.
- Tradução de `MotivoPedido` (linguagem simples, pt-BR):
  - `formato_nao_suportado` → `"Formato de arquivo não suportado. Envie PDF, DOCX ou Markdown."`
  - `arquivo_vazio` → `"O arquivo está vazio e não pôde ser processado."`
  - `pacote_excede_limites` → `"O arquivo DOCX excede os limites de segurança para descompressão."`
  - `arquivo_invalido` → `"O arquivo está corrompido ou não pôde ser lido."`
  - `documento_sem_texto` → `"Não foi encontrado texto aproveitável no documento."`
  - `conteudo_nao_suportado` → `"O conteúdo do documento excede os limites de leitura suportados."`
  - `injecao_detectada` → `"O documento foi recusado por conter instruções incompatíveis com o uso seguro."`
  - `indisponibilidade_temporaria` → `"O processamento falhou por indisponibilidade temporária. Tente enviar novamente."`
  - `erro_interno` → `"Ocorreu um erro interno ao processar o documento. Tente enviar novamente."`
- Tradução de `MotivoRecusaEnvio` (`400`/`413`/`415`/`429`):
  - `tamanho_excedido` → `"O arquivo excede o limite de 20 MiB."`
  - `formato_nao_suportado` → `"Formato de arquivo não suportado. Envie PDF, DOCX ou Markdown."`
  - `arquivo_vazio` → `"O arquivo está vazio e não pôde ser enviado."`
  - `pacote_excede_limites` → `"O arquivo DOCX excede os limites de segurança."`
  - `nome_arquivo_invalido` → `"O nome do arquivo não é válido."`
  - `limite_de_envios` → `"Limite de envios por hora atingido. Tente novamente mais tarde."`
  - `ingestoes_simultaneas` → `"Você já tem documentos em processamento. Aguarde a conclusão antes de enviar outro."`

## 4. Tela `/chat` (`WEB-CHT-001`, `WEB-ITM-001`)

### 4.1 Sessão e envio via `fetch` + SSE
- A tela mantém um `session_id` gerado no cliente (`crypto.randomUUID()` ou fallback seguro) e oferece o botão `Nova conversa` para reiniciar o histórico e gerar novo `session_id`.
- Formulário com campo rotulado (`Mensagem`) e botão `Enviar`.
- Envio: `POST /api/chat` com `fetch` (`credentials: "same-origin"`, `Content-Type: application/json`, `Accept: text/event-stream`, `X-CSRF-Token` da memória) e corpo `ChatRequest` (`{ session_id, mensagem }`). Nunca usa `EventSource`.
- Leitura incremental do stream (`response.body.getReader()` + `TextDecoder`):
  - ignora comentários SSE (`: keepalive`);
  - a cada `event: progress`, interpreta `{ stage, label, sequence, seconds }` e mostra os rótulos em ordem (`entendendo`, `buscando`, `gerando`, `verificando`) em região acessível (`role="status"`, `aria-live="polite"`);
  - ao receber `event: final`, interpreta o `ChatResponse` e **substitui** o indicador de progresso pelo resultado final único do turno.

### 4.2 Resultado final, recusa, conteúdo insuficiente, erro e conexão interrompida
- `status === "ok"`: exibe `mensagem` (quando preenchida) e a lista de `itens` (`DeliveredItem[]`).
- `status` igual a `"recusa"`, `"fora_de_escopo"`, `"conteudo_insuficiente"` ou `"erro"`: exibe a `mensagem` retornada pela API (texto puro) e **nenhum item** é renderizado.
- **Conexão interrompida antes do evento `final`** (erro de rede no `fetch`, erro ao ler o stream ou stream encerrado sem `event: final`): exibe alerta informando que a conexão foi interrompida antes do final e disponibiliza o botão `Reenviar`, que reenvia a mesma mensagem do turno interrompido.
- `401` / `403`: limpa o CSRF em memória e redireciona para `/entrar?sessao_expirada=1`.
- Outros erros HTTP (`429`, `503`, `422`, `500`): exibe mensagem amigável em `role="alert"` e permite reenviar.

### 4.3 Itens de estudo e fontes (`WEB-ITM-001`)
- **Flashcard** (`conteudo.tipo === "flashcard"`):
  - mostra inicialmente a frente (`front`) e o nível Bloom (`bloom_level`);
  - o botão `Virar cartão` revela o verso (`back`) e alterna o rótulo para `Mostrar frente`;
  - inclui o botão `Ver fontes` / `Ocultar fontes`.
- **Questão** (`conteudo.tipo === "question"`):
  - mostra enunciado (`stem`), nível Bloom e as alternativas (`options`) como opções selecionáveis;
  - ao escolher uma alternativa, exibe o retorno imediato (`Correto!` ou `Incorreto`), destaca a alternativa correta (`options[correct_index]`) e exibe a explicação (`explanation`);
  - inclui o botão `Ver fontes` / `Ocultar fontes`.
- **Fontes por item** (`GET /api/lineage/items/{item_id}`):
  - ao abrir as fontes de um item, faz `GET /api/lineage/items/{item_id}` (`credentials: "same-origin"`, `cache: "no-store"`);
  - exibe para cada citação em `citations`: documento de origem (`document_id`, ou nome correspondente quando conhecido), página (`Página N` quando `page != null`), seção (`section_path.join(" › ")` quando presente) e trecho citado (`evidence`);
  - erro na consulta de linhagem exibe alerta local no bloco de fontes sem derrubar o chat.

## 5. Conteúdo gerado somente como texto (`WEB-TXT-001`, ADR-0018)

- Todo texto vindo da API (`nome_arquivo`, `mensagem`, `front`, `back`, `stem`, `options`, `explanation`, `evidence`, `section_path`, `document_id`, detalhes de omissão) é renderizado exclusivamente como texto do React (`textContent`).
- Proibido `dangerouslySetInnerHTML`, `innerHTML` ou qualquer renderizador de HTML/markdown (já imposto pelo ESLint em `apps/web/eslint.config.mjs`).
- Um item cujo verso contenha `<img src=x onerror=alert(1)>` é exibido literalmente e nenhum elemento HTML é criado nem script executado.

## 6. Módulos públicos propostos para testes de componente (`apps/web/src/`)

- `src/api/documentReasons.ts`: `MAX_DOCUMENT_BYTES`, `ACCEPTED_DOCUMENT_EXTENSIONS`, `validateDocumentFile`, `formatDocumentReason`, `formatUploadRefusalReason`
- `src/api/sse.ts`: `readChatSseStream`, `ChatProgressEvent`, `ChatStreamResult`
- `src/components/documents/DocumentsPanel.tsx`: `DocumentsPanel`
- `src/components/chat/ChatPanel.tsx`: `ChatPanel`
- `src/components/chat/FlashcardCard.tsx`: `FlashcardCard`
- `src/components/chat/QuestionCard.tsx`: `QuestionCard`
- `src/components/chat/ItemSources.tsx`: `ItemSources`

## 7. Casos propostos para o gate G3 (arquivos novos; 7 arquivos da T-030 intactos)

| Arquivo | Tipo | Requisitos cobertos |
| --- | --- | --- |
| `apps/web/tests/documentos-componentes.test.tsx` | Vitest (componente) | `WEB-DOC-001`, `WEB-TXT-001` |
| `apps/web/tests/chat-componentes.test.tsx` | Vitest (componente) | `WEB-CHT-001`, `WEB-ITM-001`, `WEB-TXT-001` |
| `apps/web/e2e-estudo/run_e2e_estudo.py` | Roteiro de ambiente descartável E2E (API real + worker real + Postgres/Qdrant descartáveis) | Suporte E2E |
| `apps/web/e2e-estudo/documentos-chat.spec.ts` | Playwright (E2E) | `WEB-DOC-001`, `WEB-CHT-001`, `WEB-ITM-001`, `WEB-TXT-001` |
| `apps/web/e2e-estudo/acessibilidade-estudo.spec.ts` | Playwright + axe (E2E) | `WEB-ACS-001` |
| `apps/web/playwright.estudo.config.ts` | Configuração Playwright isolada da T-030 | Suporte E2E |
