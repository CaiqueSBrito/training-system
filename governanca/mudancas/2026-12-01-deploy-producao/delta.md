# Delta — empacotamento, topologia de produção, CI e runbook de deploy

Spec afetada: `governanca/specs/operacao/spec.md` (criada por esta mudança).

Fontes: proposta e G1 por delegação (2026-12-01); ADR-0010, ADR-0011, ADR-0012, ADR-0017, ADR-0019 e ADR-0020 (criadas por esta mudança); achado S8 da revisão de segurança da T-028.

## ADICIONA

### DEP-IMG-001 — Imagens das apps
O sistema DEVE construir imagens de `api`, `worker` e `web` com versões de base fixadas, processo rodando como usuário não root, sem ferramentas de build nem segredos na camada final, e com os pesos do reranker numa revisão fixada.

- Cenário: Dada cada imagem, Quando inspecionada, Então o usuário do processo não é root e não há `.env` nem chave na imagem.
- Cenário: Dada a imagem da `api`, Quando iniciada sem rede externa, Então o reranker carrega os pesos da revisão fixada.

### DEP-TOP-001 — Subida ordenada com migração única
QUANDO a pilha de produção subir, o sistema DEVE aplicar as migrações uma única vez num serviço próprio antes de iniciar `api` e `worker`, e só considerar cada serviço pronto depois do seu healthcheck.

- Cenário: Dado um banco vazio, Quando a pilha sobe, Então a cabeça do Alembic é a última migração e `api`/`worker` só iniciam depois disso.
- Cenário: Dada uma migração que falha, Quando a pilha sobe, Então `api` e `worker` não iniciam.

### DEP-PRX-001 — Borda com TLS e SSE sem buffer
O proxy de borda DEVE servir só HTTPS (HTTP redireciona), encaminhar `/api/*` para a `api` sem buffer de resposta nem timeout menor que o prazo do turno do chat, e as demais rotas para a `web`.

- Cenário: Dado um turno de chat pelo proxy, Quando o stream é lido, Então os eventos de progresso chegam antes do evento final, não todos juntos no fim.
- Cenário: Dada uma requisição HTTP, Quando enviada, Então é redirecionada para HTTPS.

### DEP-BD-001 — Papéis separados no banco
A `api` e o `worker` DEVEM se conectar ao Postgres com um papel de execução sem permissão de DDL nem de desligar gatilhos, e as migrações DEVEM rodar com um papel de migração distinto. (ADR-0020; achado S8)

- Cenário: Dado o papel de execução, Quando tenta `ALTER TABLE document_request DISABLE TRIGGER ALL` ou `DROP TABLE`, Então o banco recusa.
- Cenário: Dado o papel de execução, Quando a jornada completa roda, Então nenhuma operação legítima é recusada.

### DEP-SEG-001 — Segredos fora do repositório
O sistema DEVE ler segredos só de variáveis de ambiente do servidor, com `.env.production.example` versionado sem valores, recusar subir em produção com `API_COOKIE_SECURE` falso ou segredo obrigatório ausente, e nenhuma imagem, log ou artefato de CI DEVE conter segredo.

- Cenário: Dado um segredo obrigatório ausente, Quando a pilha sobe, Então o serviço falha nomeando a variável, sem valor no log.

### DEP-BKP-001 — Backup e restauração
O sistema DEVE oferecer backup do Postgres da aplicação e do Qdrant e um procedimento de restauração que, aplicado numa pilha nova, devolve contas, documentos prontos e linhagem consultáveis.

- Cenário: Dada uma pilha com um usuário, um documento pronto e um turno de chat, Quando o backup é restaurado numa pilha vazia, Então o usuário entra, vê o documento e consulta a linhagem do turno.

### DEP-CI-001 — Integração contínua
A cada push e pull request, o CI DEVE rodar o validador da governança, os testes Python com Postgres e Qdrant de serviço, lint, testes e build da `web` e o build das imagens, e falhar se qualquer um falhar; em `main`, DEVE publicar as imagens no GHCR com o SHA do commit.

- Cenário: Dado um teste quebrado, Quando o push é feito, Então o CI falha e nenhuma imagem é publicada.

### DEP-RUN-001 — Runbook verificado
O projeto DEVE ter um runbook de deploy (provisionamento, segredos, primeira subida, atualização, reversão, backup e restauração, rotação de chaves, exigência das cláusulas-padrão da ANPD com provedores de LLM), e a jornada completa DEVE ter sido executada uma vez pela pilha de produção local seguindo o runbook.

- Cenário: Dada uma máquina com Docker, Quando o runbook é seguido, Então cadastro, envio, ingestão e chat com fontes funcionam pelo proxy.

### DEP-RES-001 — Repetição limitada de erro transitório do provedor de modelo
QUANDO uma chamada da aplicação a um provedor de modelo (geração, juízes ou embedding) falhar com erro transitório (HTTP 408, 429, 500, 502, 503 ou 504, ou falha de conexão), o sistema DEVE repeti-la com backoff exponencial e jitter, até um número máximo configurável de tentativas e sem ultrapassar o prazo do turno, e DEVE registrar o número de tentativas no trace; erro definitivo (outros 4xx, inclusive 402) NÃO DEVE ser repetido. (Gemini API, guia de troubleshooting: "retry with exponential backoff"; achado das provas reais T-028 real-r4/r5 e T-035)

- Cenário: Dado um 503 na primeira chamada da E4 e sucesso na segunda, Quando o turno é processado, Então ele conclui com status `ok` e o trace registra 2 tentativas.
- Cenário: Dado 503 em todas as tentativas, Quando o máximo é atingido, Então o turno termina em erro de provedor sem exceder o prazo.
- Cenário: Dado um 400 ou 402, Quando a chamada falha, Então não há nova tentativa.

### DEP-OBS-001 — Traces da produção no Langfuse
QUANDO a pilha de produção subir com o perfil do Langfuse, a api e o worker DEVEM exportar seus traces ao Langfuse da pilha (configuração única de observabilidade, sem conteúdo de documento, prompt completo nem segredo nos atributos), o Langfuse DEVE subir saudável dentro dos limites de memória da topologia e o projeto e as chaves DEVEM ser provisionados de forma declarativa a partir de segredos do ambiente. (ADR-0005, ADR-0019; achado da prova do Langfuse em 2026-12-02)

- Cenário: Dada a pilha com o overlay do Langfuse, Quando um turno de chat termina, Então o trace `chat_turn` com os spans E1–E12 é lido de volta pela API pública do Langfuse.
- Cenário: Dada a pilha sem o overlay, Quando um turno termina, Então nada é exportado e o turno conclui normalmente.
- Cenário: Dado o perfil do Langfuse ocioso, Quando a pilha sobe com `--wait`, Então todos os serviços ficam saudáveis sem reinício por falta de memória.

### DEP-AUD-001 — Eventos de segurança registrados
O sistema DEVE registrar em log estruturado, sem senha, token, e-mail em claro nem conteúdo, os eventos de login com sucesso e com falha, bloqueio por limite (429), recusa de CSRF ou de origem, 401, 403 e 404 de recurso de outro dono, troca de senha, logout e exclusão de conta ou documento, com horário UTC, resultado e chaves de usuário e de origem em HMAC; a borda DEVE registrar o acesso sem os cabeçalhos `Cookie`, `Set-Cookie`, `X-CSRF-Token` e `X-File-Name`. (OWASP A09; ASVS 16.3; achados C1 da T-042)

- Cenário: Dadas 3 tentativas de login com senha errada, Quando o log de segurança é lido, Então há 3 eventos de falha com a chave HMAC da conta e nenhum e-mail ou senha em claro.
- Cenário: Dada uma requisição com cookie de sessão, Quando o log de acesso da borda é lido, Então o valor do cookie não aparece.

### DEP-LGPD-001 — Exclusão pelo titular
QUANDO o titular autenticado pedir, com CSRF e reautenticação, a exclusão de um documento seu ou da própria conta, o sistema DEVE apagar o documento ou todos os dados do titular no Postgres e no Qdrant (pedido, conteúdo, versões, chunks, pontos, linhagem e turnos ligados) e responder sem revelar dados de outro titular; os backups expiram pela retenção documentada. (LGPD art. 18, IV e VI; ASVS V14.2; achado C2 da T-042)

- Cenário: Dado um documento pronto do titular A, Quando A o apaga, Então os chunks e os pontos dele somem e o chat não o cita mais.
- Cenário: Dado o titular B, Quando ele tenta apagar o documento de A, Então recebe 404 e nada muda.
- Cenário: Dado o titular A, Quando apaga a conta, Então não consegue mais entrar e nenhum dado dele permanece no Postgres nem no Qdrant.

### DEP-SEN-001 — Senhas comuns recusadas e sessões encerráveis
O sistema DEVE recusar no cadastro e na troca de senha as senhas de uma lista embarcada das mais comuns e as que contenham o e-mail ou o nome do produto, e DEVE permitir ao titular encerrar todas as outras sessões com CSRF. (ASVS 6.2.4, 7.4.3; achados C3 e C8 da T-042)

- Cenário: Dada a senha `123456789012`, Quando o cadastro é tentado, Então a API recusa com o motivo de senha fraca.
- Cenário: Dadas duas sessões do mesmo titular, Quando ele encerra as outras, Então a outra sessão recebe 401.

### DEP-LLM-001 — Limite de tokens de saída
Toda chamada da aplicação a um modelo de linguagem DEVE ter limite configurado de tokens de saída por etapa, e os campos de texto dos itens gerados DEVEM ter tamanho máximo; resposta cortada pelo limite DEVE falhar fechada como saída inválida. (OWASP LLM10; achado C7 da T-042)

- Cenário: Dada uma resposta do modelo cortada por `MAX_TOKENS`, Quando a etapa a recebe, Então o turno trata como saída inválida, sem item parcial.

### DEP-SUP-001 — Cadeia de suprimentos verificável
O CI DEVE varrer as dependências Python e npm e as imagens em busca de vulnerabilidades conhecidas, e o deploy DEVE usar imagens referenciadas por digest, publicadas com proveniência e SBOM, sem construir imagem na VM. (OWASP A03, A08; ASVS 15.2.1; achados C5 e C6 da T-042)

- Cenário: Dada uma dependência com vulnerabilidade crítica conhecida, Quando o CI roda, Então o job de varredura falha.
- Cenário: Dado o compose de produção, Quando é lido, Então cada imagem da aplicação aparece por digest e sem `build:`.

## MODIFICA

## REMOVE
