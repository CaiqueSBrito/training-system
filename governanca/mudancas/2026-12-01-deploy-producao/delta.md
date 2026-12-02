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

## MODIFICA

## REMOVE
