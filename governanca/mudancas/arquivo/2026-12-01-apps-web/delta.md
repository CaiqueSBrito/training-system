# Delta — apps/web com conta, documentos e chat de estudo

Specs afetadas: `governanca/specs/web/spec.md` (criada por esta mudança) e `governanca/specs/api/spec.md` (AUT-CSR-002).

Fontes: proposta e G1 por delegação (2026-12-01); ADR-0011, ADR-0013, ADR-0014, ADR-0017, ADR-0018.

## ADICIONA

### AUT-CSR-002 — Recuperar o token CSRF da sessão
QUANDO um usuário com sessão válida pedir `GET /auth/csrf` na mesma origem, a API DEVE devolver o token CSRF válido dessa sessão, sem invalidar o token de outras abas da mesma sessão, com `Cache-Control: no-store`, e DEVE responder 401 sem sessão válida. (Achados F2 e S4 da T-030)

- Cenário: Dado um usuário logado que recarregou a aba, Quando a web pede o token, Então recebe um token que permite sair e trocar a senha.
- Cenário: Dadas duas abas da mesma sessão, Quando cada uma pede o token, Então as duas continuam podendo alterar estado.
- Cenário: Dada uma requisição sem cookie, Quando pede o token, Então recebe 401.

### WEB-TIP-001 — Tipos gerados do OpenAPI
A `apps/web` DEVE usar tipos e cliente gerados do OpenAPI da `apps/api` para todo dado de contrato, sem tipo de contrato escrito à mão, e o build DEVE falhar se o arquivo gerado divergir do OpenAPI atual. (ADR-0013, ADR-0014)

- Cenário: Dado um campo removido de `ChatResponse` no OpenAPI, Quando os tipos são regenerados, Então a compilação aponta o uso do campo.
- Cenário: Dado o arquivo gerado desatualizado, Quando o teste de conferência roda, Então falha.

### WEB-CTA-001 — Conta
A `apps/web` DEVE permitir cadastro, entrada, saída e troca de senha pela API, enviando `X-CSRF-Token` em toda requisição que altera estado, e DEVE mostrar falha de entrada com a mesma mensagem para e-mail inexistente e senha errada. (ADR-0017)

- Cenário: Dado um usuário novo, Quando se cadastra e entra, Então chega à tela de documentos com sessão válida.
- Cenário: Dado um usuário logado, Quando sai, Então volta à tela de entrada e as rotas protegidas redirecionam para ela.
- Cenário: Dado um 429 da API, Quando a entrada é tentada, Então a tela informa para tentar mais tarde, sem revelar se a conta existe.

### WEB-DOC-001 — Envio e estado dos documentos
A `apps/web` DEVE enviar PDF, DOCX ou Markdown à API, recusar no cliente arquivos acima de 20 MiB ou de extensão não aceita antes do envio, e mostrar o estado de cada pedido do usuário, atualizando enquanto houver pedido pendente ou em processamento.

- Cenário: Dado um Markdown válido, Quando enviado, Então aparece na lista como pendente e muda para pronto quando a ingestão termina.
- Cenário: Dado um arquivo de 25 MiB, Quando selecionado, Então a tela recusa sem chamar a API.
- Cenário: Dado um pedido recusado, Quando listado, Então o motivo aparece em linguagem simples.

### WEB-CHT-001 — Chat com progresso
A `apps/web` DEVE enviar a mensagem do chat com `fetch` e ler o stream SSE, mostrando o progresso por etapa e substituindo-o pelo resultado final único, inclusive recusa, conteúdo insuficiente e erro. (ADR-0011)

- Cenário: Dada uma mensagem válida, Quando enviada, Então os rótulos de progresso aparecem em ordem e, ao final, os itens.
- Cenário: Dado um evento final de recusa ou erro, Quando chega, Então a mensagem da API é mostrada e nenhum item aparece.
- Cenário: Dada a conexão interrompida antes do final, Quando detectada, Então a tela informa a falha e permite reenviar.

### WEB-ITM-001 — Flashcards, questionários e fontes
A `apps/web` DEVE mostrar flashcards com frente e verso, questionários com alternativas e correção depois da resposta, e as fontes de cada item com documento, página quando existir, seção e trecho, consultando a linhagem do item.

- Cenário: Dado um flashcard, Quando o usuário vira o cartão, Então vê o verso.
- Cenário: Dada uma questão, Quando o usuário escolhe uma alternativa, Então vê se acertou, a correta e a explicação.
- Cenário: Dado um item, Quando o usuário abre as fontes, Então vê o trecho citado e o documento de origem.

### WEB-TXT-001 — Conteúdo gerado só como texto
A `apps/web` DEVE renderizar todo conteúdo vindo da API (itens, fontes, nomes de arquivo, mensagens) somente como texto, sem `dangerouslySetInnerHTML` nem renderizador de HTML ou markdown. (ADR-0018; OWASP LLM05)

- Cenário: Dado um item cujo verso contém `<img src=x onerror=alert(1)>`, Quando exibido, Então aparece literalmente e nenhum script executa.
- Cenário: Dado o código da `apps/web`, Quando o lint roda, Então `dangerouslySetInnerHTML` é proibido.

### WEB-ACS-001 — Idioma, responsividade e acessibilidade
A `apps/web` DEVE estar em português do Brasil, funcionar em telas a partir de 360 px de largura e atender WCAG 2.2 AA nas telas desta mudança (rótulos, foco visível, navegação por teclado, contraste).

- Cenário: Dada a tela do chat em 360 px, Quando usada, Então não há rolagem horizontal.
- Cenário: Dadas as telas desta mudança, Quando auditadas com axe, Então não há violação de nível A ou AA.

## MODIFICA

## REMOVE
