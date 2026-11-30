# Delta — apps/worker com Procrastinate e envio de documentos pela API

Spec afetada: `governanca/specs/documentos/spec.md` (criada por esta mudança).

Fontes: proposta e G1 desta mudança (2026-11-30); ADR-0008, ADR-0010, ADR-0012, ADR-0017. Os requisitos WRK-* cumprem o ARQ-JOB-001 da mudança `2026-11-24-arquitetura-aplicacao` para a ingestão; a avaliação online fica para mudança própria.

## ADICIONA

### DOC-ENV-001 — Envio aceito e enfileirado
QUANDO um usuário autenticado enviar a `POST /documents`, com CSRF válido, um arquivo PDF, DOCX ou Markdown dentro do limite, o sistema DEVE gravar o pedido pendente com os bytes do arquivo e enfileirar o job de ingestão na mesma transação, e responder `202` com o identificador do pedido. (G1; ADR-0012)

- Cenário: Dado um Markdown válido, Quando enviado, Então a resposta é 202 com um id, e no banco existem o pedido pendente do dono da sessão e um job Procrastinate que o referencia.
- Cenário: Dado um envio sem CSRF ou sem sessão, Quando feito, Então recebe 403 ou 401 e nenhum pedido nem job é criado.
- Cenário: Dada uma falha ao enfileirar, Quando o envio é feito, Então nem o pedido nem os bytes ficam gravados.

### DOC-ENV-002 — Limite de tamanho antes da leitura
SE o arquivo enviado passar do limite configurado (padrão 20 MiB), o sistema DEVE responder `413` sem ler o corpo além do limite e sem gravar nada, inclusive com corpo enviado em partes (chunked). (G1)

- Cenário: Dado um `Content-Length` acima de 20 MiB, Quando enviado, Então a resposta é 413 antes de o corpo ser lido.
- Cenário: Dado um corpo chunked que ultrapassa 20 MiB, Quando enviado, Então a resposta é 413 e nenhum pedido é criado.

### DOC-ENV-003 — Formato pelo conteúdo
O sistema DEVE aceitar só PDF, DOCX e Markdown conferidos pelo conteúdo do arquivo, não só pela extensão ou pelo tipo declarado, e SE o formato não for aceito, DEVE responder `415` com motivo categórico sem gravar nada.

- Cenário: Dado um executável renomeado para `.pdf`, Quando enviado, Então a resposta é 415 e nada é gravado.
- Cenário: Dado um DOCX cujo pacote zip excede os limites de descompressão, Quando processado, Então a ingestão termina como recusada com motivo categórico, sem esgotar memória ou disco.

### DOC-LIM-001 — Limite de envios por usuário
O sistema DEVE limitar cada usuário a 10 envios por hora e a 2 ingestões em andamento ao mesmo tempo, configuráveis, e responder `429` acima do limite sem gravar o pedido. (G1)

- Cenário: Dados 10 envios na última hora, Quando o 11º é feito, Então a resposta é 429 e nenhum pedido é criado.
- Cenário: Dadas 2 ingestões pendentes ou em processamento do mesmo usuário, Quando um terceiro envio é feito, Então a resposta é 429.

### DOC-EST-001 — Estado da ingestão do próprio usuário
QUANDO um usuário autenticado consultar `GET /documents` ou `GET /documents/{id}`, o sistema DEVE devolver só os pedidos dele, com estado (`pendente`, `processando`, `pronto`, `recusado`, `falhou`), nome do arquivo, data e motivo categórico, e DEVE responder o mesmo 404 para pedido de outro dono e inexistente.

- Cenário: Dado um pedido do usuário A, Quando A consulta, Então recebe o estado; Quando B consulta o mesmo id, Então recebe o mesmo 404 de um id inexistente.
- Cenário: Dada uma ingestão recusada por injeção ou formato, Quando consultada, Então o motivo é categórico, sem trecho do documento nem traceback.

### DOC-ARM-001 — Bytes apagados ao terminar
QUANDO a ingestão de um pedido terminar (pronto, recusado ou falha definitiva), o sistema DEVE apagar os bytes do arquivo guardados no Postgres, mantendo o registro do pedido e o `sha256` do conteúdo. (G1)

- Cenário: Dada uma ingestão concluída, Quando o pedido é lido no banco, Então os bytes não existem mais e o `sha256` continua.
- Cenário: Dada uma falha transitória com nova tentativa prevista, Quando o job falha, Então os bytes continuam até a tentativa final.

### WRK-JOB-001 — Job de ingestão durável
O sistema DEVE executar a ingestão de cada pedido como job Procrastinate persistido no Postgres da aplicação, com tentativas limitadas, de forma que o job enfileirado sobreviva a reinício do worker. (ADR-0012; ARQ-JOB-001)

- Cenário: Dado um job enfileirado, Quando o worker é parado antes de processá-lo e iniciado de novo, Então o job é processado e o pedido termina `pronto`.
- Cenário: Dado um erro transitório do provedor de embedding, Quando o job falha, Então é tentado de novo até o limite e, esgotado, o pedido termina `falhou` com motivo categórico.

### WRK-ING-001 — Worker usa a ingestão existente
O worker DEVE processar o pedido pela ingestão existente de `packages/ingestion`, com o `owner_id` do pedido, sem alterar parse, chunking, verificação de injeção, embeddings nem indexação, e o reenvio do mesmo conteúdo pelo mesmo dono DEVE reaproveitar a versão existente (ING-REC-001).

- Cenário: Dado um documento processado pelo worker, Quando o chat do mesmo dono é chamado, Então a versão aparece no escopo e as fontes apontam para ela.
- Cenário: Dado o mesmo arquivo enviado duas vezes pelo mesmo dono, Quando os dois jobs terminam, Então existe uma só versão e nenhum chunk ou ponto duplicado.

### WRK-REC-001 — Pedido pendente sem job é reenfileirado
O sistema DEVE detectar pedido pendente sem job correspondente na fila e reenfileirá-lo, sem criar job duplicado para pedido que já tem job. (ADR-0012 item 3)

- Cenário: Dado um pedido pendente cujo job foi removido da fila, Quando a reconciliação roda, Então um novo job é criado e o pedido é processado.
- Cenário: Dado um pedido com job ativo, Quando a reconciliação roda, Então nenhum job novo é criado.

## MODIFICA

## REMOVE
