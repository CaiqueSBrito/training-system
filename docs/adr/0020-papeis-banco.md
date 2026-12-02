# ADR-0020 — Papéis do Postgres da aplicação: migração separada da execução

Estado: **Aceita** (por delegação do humano, 2026-12-01: "Continue a implementação em loop, ate ter uma aplicação pronta para deploy, caso precise tomar decisões, considere as regras de negócio busque na internet algo e resolva de forma autônoma"; registro em `governanca/progresso/progresso.md`). G1 da mudança `2026-12-01-deploy-producao`. Requisito: DEP-BD-001. Responde ao achado S8 da revisão de segurança da T-028.

## Contexto

Hoje um único papel do Postgres da aplicação (`APP_POSTGRES_USER`, o superusuário criado pela imagem oficial) aplica as migrações e também é usado pela `api` e pelo `worker`. Esse papel é dono de todas as tabelas.

As invariantes de integridade do projeto estão em gatilhos e funções do banco:

- imutabilidade de `document_version`, `chunk` e das tabelas de histórico do canônico, da auditoria e do chat (gatilhos `BEFORE UPDATE OR DELETE` e `BEFORE TRUNCATE`, migrações 0001–0005);
- dono coerente entre turno, plano, candidatos e citações (gatilhos `*_owned`, `chat_citation_canonical`, 0004);
- protocolo do pedido de documento (`document_request_transition`, `document_request_no_delete`, `document_request_no_truncate`, `document_request_content_no_truncate` e o gatilho adiado de integridade, 0008), que garante que nenhum pedido termina com bytes e que nenhum pedido ativo fica sem bytes íntegros (DOC-ARM-001).

O achado S8 da T-028 aponta o limite disso: como o papel de execução é **dono** das tabelas, ele pode `ALTER TABLE … DISABLE TRIGGER`, `DROP`, `TRUNCATE` (desligando antes o gatilho) e criar objetos. As invariantes protegem contra bug, não contra comprometimento da `api` ou do `worker` (por exemplo, injeção de SQL ou execução de código num deles). Isso vale para todo o projeto, não só para a T-028.

Fatos do Postgres 17 que sustentam a decisão:

- `ALTER TABLE` (inclusive `DISABLE TRIGGER`), `DROP`, `CREATE TRIGGER` sem o privilégio `TRIGGER` e `GRANT` sobre um objeto exigem ser **dono** do objeto ou superusuário.
- `TRUNCATE`, `TRIGGER` e `REFERENCES` são privilégios separados de `SELECT/INSERT/UPDATE/DELETE`.
- `SET session_replication_role = replica` (que desliga gatilhos de usuário) exige superusuário ou privilégio `SET` concedido sobre o parâmetro.
- Funções nascem com `EXECUTE` concedido a `PUBLIC`.
- As funções da Procrastinate (esquema vendorizado `procrastinate-3.12.0-schema.sql`) e os gatilhos do projeto **não** usam `SECURITY DEFINER` (S8): rodam com os direitos de quem chama, então quem as executa precisa de DML nas tabelas que elas tocam. O disparo de um gatilho não confere `EXECUTE` na função do gatilho; confere os privilégios nas tabelas que o corpo da função lê ou escreve.
- No Postgres 15 ou superior, `CREATE` no esquema `public` não é mais concedido a `PUBLIC` por padrão; o dono do banco é dono do esquema `public` (`pg_database_owner`).

## Decisão

### 1. Três papéis, cada um com um uso

| Papel | Atributos | Usado por | Para quê |
| --- | --- | --- | --- |
| administrador (superusuário da imagem, `APP_POSTGRES_ADMIN_USER`) | `SUPERUSER` | só o contêiner `app-postgres` na inicialização e o operador em emergência | criar os outros dois papéis e o banco; rotacionar senhas |
| **migração** (`training_migrator`) | `LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS` | só o serviço `migrate` e o backup | **dono do banco, do esquema `public` e de todos os objetos**; aplica o Alembic e os grants; faz `pg_dump` |
| **execução** (`training_app`) | `LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS`, `NOINHERIT`, sem pertencer a nenhum outro papel | `api` e `worker` | só o DML necessário e `EXECUTE` nas funções da Procrastinate que a aplicação usa |

- O papel de execução **não é dono de nada**. Por isso não consegue `ALTER TABLE` (nem `DISABLE TRIGGER`), `DROP`, `CREATE TRIGGER` nem `GRANT`.
- O papel de execução não recebe `TRUNCATE`, `TRIGGER`, `REFERENCES`, `CREATE` em esquema, `TEMPORARY` no banco nem privilégio `SET` em `session_replication_role`.
- O mesmo papel de execução serve à `api` e ao `worker` (ver Alternativas).
- Um limite de conexões por papel (`CONNECTION LIMIT`) protege o banco: execução ≥ soma dos pools da `api` e do `worker` com folga; migração pequeno (5).

### 2. Privilégios do papel de execução

Regra: **nada é concedido por padrão**. Cada tabela recebe só os privilégios que o código usa, conforme a sua natureza:

| Natureza da tabela | Privilégios | Exemplos |
| --- | --- | --- |
| histórico imutável (gatilho recusa `UPDATE`/`DELETE`/`TRUNCATE`) | `SELECT, INSERT` | `document_version`, `chunk`, `canonical_text`, `canonical_span`, `chunk_provenance`, `embedding_input`, `ingestion_audit_event`, `chat_turn`, `chat_plan`, `chat_retrieval`, `chat_candidate`, `chat_item`, `chat_citation`, `chat_verdict`, `chat_generation_attempt`, `chat_generation_call`, `chat_input_audit`, `chat_continuation` |
| estado operacional com transições controladas | `SELECT, INSERT, UPDATE` | `document_request` (sem `DELETE`; o gatilho já recusa), `ingestion_reservation`, `reconciliation_job`, `effective_chunk_decision`, `index_ack`, `app_user` |
| estado efêmero com purga pela aplicação | `SELECT, INSERT, UPDATE, DELETE` | `auth_access_token`, `auth_attempt`, `chat_rate_event`, `document_request_content` (os bytes são apagados na transação de encerramento) |
| fila Procrastinate | `SELECT, INSERT, UPDATE, DELETE` | `procrastinate_jobs`, `procrastinate_events`, `procrastinate_periodic_defers`, `procrastinate_workers` |
| controle do Alembic | `SELECT` | `alembic_version` (as apps conferem a revisão e recusam banco diferente) |

- Sequências das tabelas em que o papel insere: `USAGE, SELECT`.
- Esquema `public`: `USAGE`. Banco: `CONNECT`.
- A tabela de exemplos acima é a **matriz inicial**. A matriz definitiva fica num arquivo SQL versionado que a T-033 escreve a partir do código e prova com a jornada completa (cenário 2 do DEP-BD-001). Toda tabela presente no banco na cabeça do Alembic precisa ter uma linha na matriz; tabela sem decisão faz o `migrate` falhar (ver item 4).

### 3. Funções da Procrastinate

- `REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA public FROM PUBLIC` e `ALTER DEFAULT PRIVILEGES FOR ROLE training_migrator REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC`.
- `GRANT EXECUTE` ao papel de execução **só** nas funções que a Procrastinate 3.12.0 chama a partir das consultas da biblioteca, conferidas no `procrastinate/sql/queries.sql` da versão fixada:
  - enfileirar: `procrastinate_defer_jobs_v2`, `procrastinate_defer_periodic_job_v3` (tarefa periódica de reconciliação);
  - executar: `procrastinate_fetch_job_v2`, `procrastinate_finish_job_v1`, `procrastinate_retry_job_v2`, `procrastinate_cancel_job_v1`;
  - ciclo do worker: `procrastinate_register_worker_v1`, `procrastinate_unregister_worker_v1`, `procrastinate_update_heartbeat_v1`, `procrastinate_prune_stalled_workers_v1`.
- As funções de gatilho (do projeto e da Procrastinate) não recebem `EXECUTE`: o disparo não precisa dele, e sem ele o papel de execução não as chama diretamente.
- Atualizar a Procrastinate obriga a refazer esta lista a partir do `queries.sql` da nova versão, na mesma mudança que atualiza o esquema vendorizado.

### 4. Como os grants são aplicados

1. **Criação dos papéis** (uma vez, volume vazio): um script de inicialização do contêiner `app-postgres` (`/docker-entrypoint-initdb.d`), executado pelo superusuário da imagem, cria `training_migrator` e `training_app` com as senhas lidas das variáveis do serviço, cria o banco da aplicação com dono `training_migrator` e revoga de `PUBLIC` o `CONNECT` e o `TEMPORARY` do banco. É idempotente (`IF NOT EXISTS`/`DO` bloco) para poder ser reaplicado à mão pelo runbook.
2. **A cada subida, o serviço `migrate`**, conectado como `training_migrator` (nunca como superusuário):
   1. aplica `training_lineage.migrate(engine, 'head')`;
   2. aplica o arquivo de grants (revogações e concessões do item 2 e do item 3) numa transação, de forma idempotente;
   3. confere que toda tabela e função do esquema `public` tem decisão explícita, e que o papel de execução não é dono de nenhum objeto, não tem `TRUNCATE`/`TRIGGER`/`REFERENCES` em nenhuma tabela e não tem `EXECUTE` em função fora da lista. Se algo falha, o `migrate` termina com erro e `api`/`worker` não sobem (DEP-TOP-001).
3. As senhas vivem só nas variáveis de ambiente do servidor: a do administrador só no serviço `app-postgres`; a de migração só no `migrate` (e no backup); a de execução só na `api` e no `worker`.
4. A rotação de senha é feita pelo administrador com `ALTER ROLE … PASSWORD` seguida do reinício do serviço que usa o papel (runbook).

### 5. Impacto nos testes

- Os testes atuais usam um papel só (o superusuário do `infra/compose.yaml` de desenvolvimento), criam bancos descartáveis com `CREATE DATABASE … TEMPLATE template0` e, em algumas fixtures, usam `DISABLE TRIGGER` (`apps/api/tests/api_documentos_support.py`) ou provam que `TRUNCATE` é recusado. **Esses testes continuam como estão**: a fixture de preparação e de limpeza é papel de administrador por natureza, e os casos aprovados não são alterados.
- A prova do DEP-BD-001 é **nova** e roda contra o mesmo arquivo de grants de produção: num banco descartável migrado por um papel de migração descartável, um papel de execução descartável (papéis do Postgres são do cluster inteiro, então os nomes levam sufixo aleatório e são removidos no fim) tenta `ALTER TABLE document_request DISABLE TRIGGER ALL`, `DROP TABLE`, `TRUNCATE`, `CREATE TABLE`, `SET session_replication_role = replica` e `SELECT` numa função da Procrastinate fora da lista, e o banco recusa cada um com `42501` (privilégio insuficiente ou não é dono); e a jornada completa (cadastro, login, envio, ingestão pelo worker, chat, linhagem, purga de tentativas) roda conectada como esse papel sem nenhuma recusa.
- A pilha de produção local da T-035 já sobe com os três papéis; a jornada pelo Caddy é a segunda prova do cenário 2.

## Alternativas consideradas

| Opção | Por que não |
| --- | --- |
| Manter um papel só (situação atual) | é o achado S8: comprometer a `api` ou o `worker` desliga as invariantes do banco |
| Um papel de execução por app (`training_api` e `training_worker`) | estreita mais (a `api` não precisaria de `fetch_job` nem de escrever o canônico), mas a `api` e o `worker` rodam a mesma base de código e os mesmos pacotes de domínio (ADR-0010), na mesma VM e zona de confiança, e o worker escreve quase tudo que a api escreve; dobra senhas, matriz e provas. Fica como evolução se a `api` ganhar superfície própria que justifique |
| `SECURITY DEFINER` nas funções da fila e dos protocolos, com o papel de execução sem DML direto | muda o esquema vendorizado da Procrastinate e cada função `SECURITY DEFINER` vira superfície de escalada (`search_path`, argumentos); exige reescrever o acesso a dados como funções |
| Row-Level Security por `owner_id` | protege isolamento entre donos, não as invariantes de gatilho do S8; o isolamento já é feito no SQL das apps; pode vir numa mudança própria |
| Grants por `ALTER DEFAULT PRIVILEGES` amplos (todo DML em toda tabela nova) | concede `DELETE`/`UPDATE` em tabelas imutáveis e em tabelas futuras sem decisão; a matriz explícita com verificação no `migrate` faz uma tabela nova sem decisão falhar alto |
| Migrações rodando como superusuário | o superusuário passaria a viver em mais um serviço; o dono do esquema basta para tudo o que as migrações fazem (o `CREATE EXTENSION IF NOT EXISTS plpgsql` do esquema da Procrastinate é inofensivo porque a linguagem já vem instalada) |

## Consequências

- Um comprometimento da `api` ou do `worker` fica limitada ao DML da matriz: não desliga gatilhos, não apaga histórico imutável, não muda esquema. Continua podendo enfileirar tarefas registradas e escrever dados de qualquer dono, o que os testes de isolamento por dono e a revisão de segurança continuam cobrindo.
- Toda migração nova que cria tabela ou função precisa atualizar a matriz de grants na mesma mudança; a verificação do `migrate` e o teste da prova do DEP-BD-001 falham se faltar. Isso entra nas instruções do papel `rag-backend` (dono das migrações) pela mudança que arquiva este delta.
- O backup é feito com o papel de migração (dono de tudo, sem superusuário); a restauração recria os papéis pelo script de inicialização antes do `pg_restore` (design da mudança).
- Bancos de desenvolvimento existentes continuam com o papel único; produção nasce com os três papéis. Passar um banco existente para este modelo é `REASSIGN OWNED BY <papel antigo> TO training_migrator` seguido do `migrate`, descrito no runbook.
- `APP_POSTGRES_USER`/`APP_POSTGRES_PASSWORD` continuam sendo as variáveis que as apps leem; em produção elas recebem o papel de execução. O `migrate` recebe as credenciais do papel de migração pelas mesmas variáveis no seu próprio ambiente. Nenhuma mudança de código é necessária nas apps.
