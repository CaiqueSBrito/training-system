# Interface API para web — T-037

`GET /auth/csrf`, mesma origem, cookie `__Host-training_session` enviado pelo navegador. Não requer X-CSRF-Token nem corpo.

200, `Content-Type: application/json`, `Cache-Control: no-store`:

```json
{"csrf_token":"<64 caracteres hexadecimais>"}
```

O modelo `CsrfResponse` está no OpenAPI para esta resposta e para a resposta 200 de login. O login mantém o mesmo formato e os atributos existentes do cookie. O valor acima descreve o formato, não é um token utilizável.

Guardar o token somente em memória e enviá-lo como `X-CSRF-Token` nas operações mutáveis autenticadas. Recuperar após recarregar a aba ou abrir nova aba; chamadas sucessivas na mesma sessão preservam os tokens das demais abas. Logout/troca de senha bem-sucedidos continuam revogando conforme o contrato existente; recuperar não prolonga o limite absoluto da sessão.

401: `{"detail":"Unauthorized"}` se sessão ausente, inválida, expirada ou usuário inativo. 403: origem recusada pela política existente. POST: 405. Todas essas respostas têm no-store. A web deve tratar falha de recuperação/logout como falha; só anunciar encerramento após confirmação da API ou sessão comprovadamente inválida.

Também atualizado no OpenAPI: POST /documents pode responder 503 com `{"detail":"mensagem"}` e Retry-After (segundos) quando o orçamento de upload está cheio. GET /documents/{pedido_id} responde 404 `{"detail":"Not Found"}` tanto para UUID malformado quanto inexistente ou de outro dono.

Configuração necessária no backend: API_CSRF_SECRET aleatório e independente, compartilhado entre réplicas. Nenhum segredo deve ser inserido no bundle web. A implementação da web e a regeneração dos tipos são do papel frontend.

Upload: somente um corpo em recepção por dono/processo; tentativa concorrente do mesmo dono recebe 429 {"motivo":"ingestoes_simultaneas"} antes de consumir vaga global. Prazo total de recepção (DOCUMENTS_BODY_TIMEOUT_SECONDS, padrão 60; alias API_DOCUMENTS_BODY_TIMEOUT_SECONDS prioritário) excedido retorna 408 {"detail":"Prazo de recepção do documento excedido"}, sem gravar pedido/job. O 408 está no OpenAPI. X-File-Name com bytes não ASCII crus recebe 400 nome_arquivo_invalido; usar UTF-8 percent-encoded.

Atualização R2: API_CSRF_SECRET exige pelo menos 32 bytes UTF-8 e precisa ser diferente de API_ATTEMPT_KEY_SECRET. Tokens novos usam rótulo de domínio csrf-v1: no HMAC; o formato da resposta continua igual. Tokens emitidos antes da atualização continuam aceitos pelo digest gravado na própria sessão, sem invalidar outras abas. O parâmetro pedido_id volta a publicar format: uuid, mantendo 404 para entrada malformada. A variável canônica de prazo é API_DOCUMENTS_BODY_TIMEOUT_SECONDS; DOCUMENTS_BODY_TIMEOUT_SECONDS permanece alias legado, com prioridade da forma canônica. Por decisão do coordenador msg_afd4698c86d3, 408 continua sem gastar a cota por janela nesta rodada (risco residual aceito).
