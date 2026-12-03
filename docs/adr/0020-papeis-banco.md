# ADR-0020 — Papéis do Postgres da aplicação: migração separada da execução

Estado: **Aceita** (por delegação do humano, 2026-12-01: "Continue a implementação em loop, ate ter uma aplicação pronta para deploy, caso precise tomar decisões, considere as regras de negócio busque na internet algo e resolva de forma autônoma"; registro em `governanca/progresso/progresso.md`). G1 da mudança `2026-12-01-deploy-producao`. Requisito: DEP-BD-001. Responde ao achado S8 da revisão de segurança da T-028. Emendada em 2026-12-03 (item 6 novo, exclusão pelo titular; por delegação do humano, T-044, requisito DEP-LGPD-001).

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

Regra: **nada é concedido por padrão**. Cada tabela recebe só os privilégios que o código usa. A matriz foi levantada no código de `packages/lineage`, `packages/ingestion`, `packages/generation`, `packages/retrieval`, `apps/api` e `apps/worker` (todo `INSERT`, `UPDATE`, `DELETE`, `ON CONFLICT`, `SELECT … FOR UPDATE/FOR SHARE`) e nos corpos das funções de gatilho, que rodam com os direitos de quem chama.

Duas regras do Postgres decidem linhas da matriz, ambas provadas na sonda R2 (`evidencias/T-032/sonda-privilegios-pg17-r2.txt`):

- `SELECT … FOR UPDATE`/`FOR SHARE` exige o privilégio `UPDATE` na tabela bloqueada. Sem ele, o bloqueio é recusado com `42501`.
- `INSERT … ON CONFLICT DO UPDATE` exige `UPDATE`; `ON CONFLICT DO NOTHING` só exige `INSERT`.

| Natureza da tabela | Privilégios | Tabelas | Por quê |
| --- | --- | --- | --- |
| histórico imutável, só anexado | `SELECT, INSERT` | `canonical_text`, `canonical_span`, `chunk_provenance`, `embedding_input`, `ingestion_audit_event`, `chat_turn`, `chat_plan`, `chat_retrieval`, `chat_candidate`, `chat_item`, `chat_citation`, `chat_verdict`, `chat_input_audit`, `chat_generation_call`, `chat_generation_attempt` | só `INSERT` e leitura; gatilhos recusam `UPDATE`/`DELETE`/`TRUNCATE` |
| histórico imutável **bloqueado por linha** | `SELECT, INSERT, UPDATE` | `document_version`, `chunk` | `SELECT … FOR UPDATE` em `document_version` (`repository.py:78`, via `_owned_version(lock=True)`); `FOR UPDATE`/`FOR SHARE OF chunk` em `repository.py:89`, `:558`, `:643`; e o gatilho `t011_audit_insert` (migração 0003) faz `SELECT … FROM chunk … FOR UPDATE` com os direitos de quem insere a auditoria. O `UPDATE` serve **só para o bloqueio**: os gatilhos `document_version_immutable_rows` e `chunk_immutable_rows` recusam qualquer alteração de conteúdo (`23514`), e `DELETE`/`TRUNCATE` continuam sem privilégio |
| só anexado, sem gatilho de imutabilidade | `SELECT, INSERT` | `chat_rate_event` | contagem e `INSERT` (`chat.py:329-333`, `chat_execution.py:64-68`); nenhum código apaga ou altera |
| estado operacional | `SELECT, INSERT, UPDATE` | `document_request` | `FOR UPDATE` (`documentos.py:96`, `:144` com `FOR UPDATE OF r SKIP LOCKED`) e `UPDATE` das transições; `DELETE`/`TRUNCATE` sem privilégio e também recusados por gatilho |
| | `SELECT, INSERT, UPDATE` | `ingestion_reservation`, `reconciliation_job` | `FOR UPDATE` e `UPDATE` (`repository.py:327-404`, `:449-520`); `ON CONFLICT DO NOTHING` da reserva (`:345`) |
| | `SELECT, INSERT, UPDATE` | `effective_chunk_decision`, `index_ack` | `ON CONFLICT DO UPDATE` (`repository.py:280`, `:553`) |
| | `SELECT, INSERT, UPDATE` | `chat_continuation` | `ON CONFLICT (owner_id, session_id) DO UPDATE` (`chat.py:432-435`); não tem gatilho de imutabilidade |
| | `SELECT, INSERT, UPDATE` | `app_user` | cadastro, troca de senha pelo `fastapi-users` e `FOR UPDATE NOWAIT` (`auth.py:117`, `app.py:206`); exclusão de conta não está montada |
| efêmero com purga pela aplicação | `SELECT, INSERT, UPDATE, DELETE` | `auth_access_token` | `UPDATE last_seen_at` (`database.py:79`), logout e revogação (`database.py:90`, `app.py:220`), purga com `FOR UPDATE SKIP LOCKED` (`limits.py:53-57`) |
| | `SELECT, INSERT, UPDATE, DELETE` | `auth_attempt` | reserva e remoção (`limits.py:103`, `:140`); purga com `FOR UPDATE SKIP LOCKED` (`limits.py:44-48`), que exige `UPDATE` |
| | `SELECT, INSERT, DELETE` | `document_request_content` | bytes gravados no envio e apagados no encerramento (`documentos.py:79`, `:124`); nunca alterados |
| fila Procrastinate | `SELECT, INSERT, UPDATE, DELETE` | `procrastinate_jobs`, `procrastinate_events`, `procrastinate_periodic_defers`, `procrastinate_workers` | as funções da fila rodam com os direitos de quem chama e escrevem nessas tabelas |
| controle do Alembic | `SELECT` | `alembic_version` | as apps conferem a revisão e recusam banco diferente (`apps/worker/.../app.py:20`) |

- Sequências das tabelas em que o papel insere: `USAGE, SELECT`.
- Esquema `public`: `USAGE`. Banco: `CONNECT`.
- Esta é a matriz da revisão R2. Na sonda R2 ela foi aplicada ao esquema real migrado até a 0008 e cobriu as 33 tabelas, sem nenhuma tabela sem decisão. A T-033 transcreve a matriz para o arquivo SQL versionado e a prova com a jornada completa (cenário 2 do DEP-BD-001). Toda tabela presente no banco na cabeça do Alembic precisa ter uma linha na matriz; tabela sem decisão faz o `migrate` falhar (ver item 4).
- Migração nova que adiciona `FOR UPDATE`/`FOR SHARE`, `ON CONFLICT DO UPDATE` ou `DELETE` numa tabela precisa revisar a linha dela.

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

### 6. Exclusão pelo titular por função `SECURITY DEFINER` (emenda de 2026-12-03)

> **Emenda de 2026-12-03**, por delegação do humano ("Continue a implementação em loop, ate ter uma aplicação pronta para deploy, caso precise tomar decisões, considere as regras de negócio busque na internet algo e resolva de forma autônoma"), registrada em `governanca/mudancas/2026-12-01-deploy-producao/tarefas/T-044.md` (Decisões e conflitos, 2026-12-03). Os itens 1 a 5 continuam valendo; este item acrescenta um caminho e não afrouxa nenhum outro.

**Motivo.** O achado C2 da revisão OWASP (ASVS-04; `evidencias/T-042/consolidado.md`) pede que o titular apague um documento e a própria conta (LGPD, art. 18, IV e VI; art. 16). Duas regras do projeto impedem isso hoje. O item 2 nega `DELETE` ao papel de execução nas tabelas de histórico, em `document_version`, `chunk`, `document_request`, `app_user` e nas tabelas operacionais da ingestão. E os gatilhos de imutabilidade das migrações 0001, 0002, 0003, 0004, 0005 e 0008 recusam a exclusão com `23514`. Dar `DELETE` ao papel de execução, ou deixá-lo desligar gatilhos, devolveria o achado S8. A exclusão física passa então por **um caminho único**: funções do banco, de dono `training_migrator`, que só o papel de execução pode chamar.

O *crypto-shredding* (cifrar por titular e destruir a chave) foi descartado. Ainda não há consenso de que ele conte como eliminação (EDPB, Guidelines 02/2025), e ele exigiria cifrar colunas e o índice vetorial.

#### 6.1 Interface

Uma migração aditiva nova em `packages/lineage` (papel `rag-backend`, T-044) cria:

| Objeto | Assinatura | Retorno | Erros |
| --- | --- | --- | --- |
| função | `public.erase_document(p_owner text, p_request uuid, p_owner_hmac text, p_target_hmac text)` | `uuid` do recibo | `P0002` (`no_data_found`): o pedido não existe **ou** é de outro dono, com a mesma resposta nos dois casos; `55006` (`object_in_use`): um pedido do mesmo documento está `processando`; `22023`: HMAC fora do formato |
| função | `public.erase_owner(p_owner text, p_owner_hmac text)` | `uuid` do recibo | `P0002`: não existe `app_user` com `id::text = p_owner`; `55006`: algum pedido do dono está `processando`; `22023` |
| tabela | `public.erasure_receipt(receipt_id uuid PRIMARY KEY, scope text CHECK (scope IN ('document','owner')), owner_hmac text, target_hmac text NULL, erased_at timestamptz, counts jsonb)` | — | imutável: gatilhos recusam `UPDATE`, `DELETE` e `TRUNCATE` sem exceção |

- O "documento" da API é o pedido (`document_request.request_id`, o `pedido_id` de `GET /documents/{id}`). Se o pedido tem `document_version_id`, `erase_document` apaga essa versão e **todos** os pedidos do mesmo dono que apontam para ela, porque são o mesmo conteúdo (`document_version_owner_sha256`). Se o pedido não tem versão (`pendente`, `recusado` ou `falhou` sem versão), apaga só o pedido e o seu conteúdo.
- **Sem dado pessoal no recibo**. `owner_hmac` é o HMAC-SHA256 do `owner_id` e `target_hmac` é o HMAC-SHA256 do `request_id`, ambos em hexadecimal (`^[0-9a-f]{64}$`), calculados pela aplicação com `API_ATTEMPT_KEY_SECRET` e os rótulos `b"erasure-owner-v1:"` e `b"erasure-target-v1:"`. A chave não entra no banco, por isso o HMAC chega pronto como argumento. `counts` traz só o nome de cada tabela e o número de linhas apagadas. O recibo não guarda e-mail, nome de arquivo, texto nem identificador em claro.
- As duas funções são `SECURITY DEFINER`, `LANGUAGE plpgsql`, `SET search_path = pg_catalog, public, pg_temp`, com todo nome qualificado por `public.`. Elas são criadas pela migração rodando como `training_migrator`, que fica sendo o dono. O papel de execução não tem `CREATE` em esquema nem `TEMPORARY` no banco (item 1), então não consegue colocar objetos no caminho de busca.
- Cada função roda numa transação da aplicação e começa travando as linhas: os pedidos alvo com `SELECT … FOR UPDATE` e, em `erase_owner`, o `app_user` com `FOR UPDATE`. A trava impede que um envio ou uma ingestão concorrente do mesmo dono crie linhas novas no meio da cascata.

#### 6.2 O sinal de exclusão e como os gatilhos o verificam

1. Depois das travas, a função executa `set_config('training.erasure', p_owner, true)`. O terceiro argumento `true` limita o valor à transação corrente. Antes de retornar, a função volta o valor para `''` com `set_config('training.erasure', '', true)`.
2. As funções de gatilho que hoje recusam a exclusão (`reject_chunk_mutation`, `reject_document_version_mutation`, `t011_immutable`, `chat_reject_mutation` e `document_request_no_delete`) passam a aceitar **só** `TG_OP = 'DELETE'` **por linha**, e só quando as três condições abaixo valem juntas. Nos outros casos elas recusam com `23514`, como antes:
   - `current_setting('training.erasure', true)` não é vazio e é igual ao **dono da linha** (`OLD`);
   - `current_user` é o dono da tabela do gatilho (`pg_class.relowner` de `TG_RELID`). Dentro de uma função `SECURITY DEFINER`, `current_user` é o `training_migrator`. Na sessão do papel de execução não é, então definir `training.erasure` por conta própria não abre nada. Além disso, o papel de execução continua sem `DELETE` nessas tabelas;
   - o dono da linha é obtido da própria linha, quando ela tem `owner_id` (`document_version`, `document_request`, `ingestion_audit_event`, `chat_turn`, `chat_candidate`, `chat_citation`). Nas outras, ele é obtido pela cadeia de pais: `chunk` e `canonical_text` → `document_version`; `canonical_span` → `canonical_text` → `document_version`; `chunk_provenance` e `embedding_input` → `chunk` → `document_version`; `chat_plan`, `chat_retrieval`, `chat_item`, `chat_input_audit`, `chat_generation_call` e `chat_generation_attempt` → `chat_turn`; `chat_verdict` → `chat_item` → `chat_turn`. Se não for possível determinar o dono, a exclusão é recusada.
3. `UPDATE` e `TRUNCATE` continuam recusados sempre, com ou sem o sinal.
4. O gatilho adiado `document_request_integrity` dispara ao apagar `document_request_content`, e por isso também lê o sinal. Se o pedido não existe mais, ele passa a aceitar (`RETURN NULL`) somente quando o sinal estava definido e `current_user` é o dono da tabela. Nos outros casos ele continua recusando com `pedido ausente`. O pedido só some pelo caminho do item 2, que já conferiu o dono.

#### 6.3 Ordem da cascata

A ordem vai **dos filhos para os pais**. Assim cada gatilho ainda encontra o pai para derivar o dono, e nenhuma chave estrangeira fica pendente. Os grupos abaixo valem para as duas funções. Em `erase_document`, o escopo é a versão V do pedido e o conjunto T de turnos de chat do dono que têm candidato ou citação em algum `chunk` de V, porque os itens gerados carregam texto do documento. Em `erase_owner`, o escopo é tudo com aquele dono.

| Passo | Grupo | Tabelas, nesta ordem |
| --- | --- | --- |
| 1 | travas e verificação | `document_request` (e `app_user` em `erase_owner`) `FOR UPDATE`; recusa `55006` se algum pedido do escopo está `processando`; liga o sinal |
| 2 | histórico de chat | `chat_generation_attempt`, `chat_generation_call`, `chat_input_audit`, `chat_verdict`, `chat_citation`, `chat_candidate`, `chat_item`, `chat_retrieval`, `chat_plan`, `chat_continuation` (as que apontam para T), `chat_turn`; em `erase_owner`, também `chat_rate_event` do dono |
| 3 | estado operacional da ingestão | `index_ack`, `effective_chunk_decision`, `reconciliation_job`, `ingestion_reservation` |
| 4 | canônico e auditoria | `ingestion_audit_event`, `embedding_input`, `chunk_provenance`, `canonical_span`, `canonical_text` |
| 5 | conteúdo e pedido | `document_request_content` (cascata de `document_request`) e `document_request` |
| 6 | versões e chunks | `chunk`, `document_version` |
| 7 | sessões e usuário (só `erase_owner`) | `auth_access_token` (cascata de `app_user`) e `app_user` |
| 8 | recibo | desliga o sinal e insere uma linha em `erasure_receipt` |

As referências internas de `ingestion_audit_event` e de `chat_generation_call` (`triage_event_id`, `judge_event_id`, `supersedes_decision_id`, `repairs_call_id`) são apagadas num único `DELETE` por tabela, e as chaves estrangeiras são conferidas no fim do comando. A transação inteira é atômica: se qualquer passo falhar, nada é apagado e nenhum recibo é gravado.

#### 6.4 Grants e verificação do `migrate`

- `infra/postgres/grants.sql` ganha `GRANT EXECUTE ON FUNCTION public.erase_document(text, uuid, text, text), public.erase_owner(text, text) TO {app_role}`. O `REVOKE EXECUTE … FROM PUBLIC` que já existe continua tirando o `EXECUTE` padrão de `PUBLIC`.
- A matriz do item 2 ganha a categoria **sem privilégio**, com `erasure_receipt`: o papel de execução não lê nem escreve nessa tabela, e só as funções inserem nela. A linha de `app_user` deixa de dizer "exclusão de conta não está montada" e passa a dizer "exclusão só por `erase_owner`". Nenhuma outra linha muda: o papel de execução **continua sem `DELETE` direto** nas tabelas da cascata.
- A verificação do item 4.2.3 passa a exigir também que:
  - as duas funções existam com essas assinaturas, sejam `prosecdef`, tenham `proconfig` com o `search_path` acima e tenham `training_migrator` como dono;
  - nenhuma outra função do esquema seja `SECURITY DEFINER`;
  - `EXECUTE` nelas seja concedido só ao papel de execução.
  
  Se qualquer uma dessas condições falhar, o `migrate` falha.
- A prova do DEP-BD-001 (item 5) ganha estes casos:
  - o papel de execução, mesmo com `set_config('training.erasure', <dono>, false)` na própria sessão, continua recebendo `42501` ou `23514` em `DELETE` direto;
  - `erase_document` com um pedido de outro dono devolve `P0002` sem apagar nada;
  - depois de `erase_owner`, não sobra nenhuma linha com aquele dono em nenhuma tabela da cascata, e o recibo não contém o `owner_id` em claro.

#### 6.5 O que fica para a aplicação (T-044)

- **Rotas**: `DELETE /documents/{id}` e `DELETE /users/me`, com CSRF (ADR-0017, item 7) e reautenticação pela senha atual. `P0002` → 404, igual ao de um documento inexistente. `55006` → 409 "documento em processamento, tente novamente".
- **Jobs da Procrastinate**: na mesma transação e antes de chamar a função, a aplicação cancela o job pendente de cada pedido do escopo (`procrastinate_cancel_job_v1`, já concedido no item 3). Depois do commit, ela apaga as linhas de `procrastinate_jobs` desses pedidos, o que o item 2 já permite. Um worker que pegue um job cujo pedido não existe mais termina sem efeito.
- **Pontos no Qdrant**: o Qdrant fica fora do Postgres, então a remoção é da aplicação. Ela apaga por filtro de payload (`owner_id` e, no documento, `document_version_id`) com `wait=true`, **antes** de chamar a função. Depois do commit, faz uma segunda varredura com o mesmo filtro para remover pontos que uma indexação concorrente tenha escrito entre as duas etapas. As duas chamadas são idempotentes. Se a função falhar, o pedido é repetido inteiro, e um documento sem pontos fica apenas sem resultados de busca até a nova tentativa.
- **Sessão e tentativas**: em `erase_owner`, a cascata apaga todos os tokens de acesso, e a resposta limpa o cookie. As linhas de `auth_attempt` guardam só HMAC e expiram pela purga da janela (`limits.py`). A aplicação pode apagar a chave de conta do e-mail, porque tem `DELETE` nessa tabela.
- **Eventos de segurança** (T-043): a exclusão registra o evento com o `receipt_id`, sem e-mail nem `owner_id` em claro.

#### 6.6 Retenção nos backups

- Os backups cifrados (`age`) do Postgres e dos snapshots do Qdrant seguem a retenção do runbook, `BACKUP_KEEP_DAILY=7` e `BACKUP_KEEP_WEEKLY=4` (`docs/operacao/deploy.md`). Um dado apagado sai de todos os backups em **até 4 semanas e alguns dias**. Até lá ele existe só de forma cifrada, sem acesso da aplicação, e o runbook informa esse prazo ao titular.
- **Restauração**: o `erasure_receipt` também entra no backup. Depois de restaurar um backup mais antigo que um recibo, o operador roda o passo do runbook que reaplica as exclusões. Como o papel de migração, com a chave da aplicação, ele calcula os HMACs dos `app_user.id` e `document_request.request_id` restaurados, compara com os recibos de `erased_at` posterior à data do backup e chama `erase_owner` ou `erase_document` para cada um que coincidir, antes de abrir o tráfego. Restaurar o Qdrant segue a mesma lista, com os filtros do item 6.5.

**Fontes**: PostgreSQL 17, *CREATE FUNCTION*, seção "Writing `SECURITY DEFINER` Functions Safely" (`search_path` fixo com `pg_temp` por último, `REVOKE EXECUTE … FROM PUBLIC`), <https://www.postgresql.org/docs/17/sql-createfunction.html>; PostgreSQL 17, *System Administration Functions* (`set_config` com `is_local`), <https://www.postgresql.org/docs/17/functions-admin.html>; EDPB, *Guidelines 02/2025 on processing of personal data through blockchain technologies* (eliminação e o limite da destruição de chave); Lei nº 13.709/2018 (LGPD), art. 16 e art. 18, IV e VI; OWASP ASVS 5.0, V14.2; `evidencias/T-042/owasp-asvs-l2.md` (ASVS-04).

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
- O backup é feito com o papel de migração (dono de tudo, sem superusuário). Na restauração, o script de inicialização recria os papéis antes do `pg_restore`. O `pg_restore` roda com `--no-owner --no-acl`, e o `migrate` reaplica e verifica os grants (design da mudança, §9).
- Bancos de desenvolvimento existentes continuam com o papel único; produção nasce com os três papéis. Passar um banco existente para este modelo é `REASSIGN OWNED BY <papel antigo> TO training_migrator` seguido do `migrate`, descrito no runbook.
- `APP_POSTGRES_USER`/`APP_POSTGRES_PASSWORD` continuam sendo as variáveis que as apps leem; em produção elas recebem o papel de execução. O `migrate` recebe as credenciais do papel de migração pelas mesmas variáveis no seu próprio ambiente. Nenhuma mudança de código é necessária nas apps.
