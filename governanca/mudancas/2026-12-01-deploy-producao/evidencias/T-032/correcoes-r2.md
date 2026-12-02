# T-032 — correções da rodada R2 (revisão google reprovada)

Autor: `arquiteto` (anthropic), 2026-12-02. Despacho `ctx_30a8dd815130`. Estas são as correções do autor; a aprovação volta para a revisão google. Nada foi commitado. Nenhum arquivo de código, de infraestrutura ou frontmatter foi editado.

## Achado 1 — matriz de privilégios da ADR-0020

| Ponto da revisão | Correção | Onde | Prova | Status |
| --- | --- | --- | --- | --- |
| `chat_continuation` estava como histórico imutável (`SELECT, INSERT`), mas `chat.py:432-435` faz `ON CONFLICT DO UPDATE` | passa a `SELECT, INSERT, UPDATE`; ela não tem gatilho de imutabilidade (só `HISTORY` da 0004 tem) | ADR-0020 §2 | sonda R2: os dois upserts (inserção e atualização) passam; sem `UPDATE`, o upsert com conflito é recusado com `42501` | Passou (sonda) |
| `document_version` e `chunk` recebem `SELECT … FOR UPDATE`/`FOR SHARE` (`repository.py:78`, `:89`, `:558`, `:643`), o que exige `UPDATE` | passam a `SELECT, INSERT, UPDATE`, com a justificativa na matriz: o `UPDATE` serve só ao bloqueio, os gatilhos `*_immutable_rows` recusam alteração de conteúdo e `DELETE`/`TRUNCATE` continuam sem privilégio | ADR-0020 §2 | sonda R2: `FOR UPDATE`, `FOR UPDATE OF chunk` com junção, `FOR SHARE` e `FOR SHARE OF chunk` passam; `UPDATE document_version` e `UPDATE chunk` são recusados pelo gatilho com `23514 … is immutable`; `DELETE`/`TRUNCATE chunk` dão `42501`; sem `UPDATE`, `FOR UPDATE`/`FOR SHARE` dão `42501` | Passou (sonda) |
| Revisar toda a matriz contra o código | varredura de `INSERT`, `UPDATE`, `DELETE`, `ON CONFLICT`, `FOR UPDATE/SHARE` em `packages/*/src` e `apps/*/src`, e dos corpos das funções de gatilho das migrações | ADR-0020 §2: a matriz agora tem uma coluna "Por quê" com arquivo e linha | ver achados adicionais abaixo | Passou (inspeção) |

Achados adicionais da varredura, já corrigidos na matriz:

- **Gatilho `t011_audit_insert` (migração 0003, linha 284)** faz `SELECT * INTO c FROM chunk … FOR UPDATE`. Ele roda com os direitos de quem insere em `ingestion_audit_event`, o que é mais um motivo para o `UPDATE` em `chunk`. Os outros dois `FOR UPDATE` dentro de funções de gatilho são em `ingestion_reservation` (0003:414) e `document_request` (0008:91), tabelas que já tinham `UPDATE`.
- **`chat_rate_event`** estava com `DELETE` sem uso. Nenhum código apaga ou altera essa tabela (só contagem e `INSERT` em `chat.py:329-333` e `chat_execution.py:64-68`), então passa a `SELECT, INSERT`. A sonda confirma a recusa de `DELETE` com `42501`.
- **`document_request_content`** estava com `UPDATE` sem uso. Ela só recebe `INSERT` e `DELETE` (`documentos.py:79`, `:124`), então passa a `SELECT, INSERT, DELETE`. A sonda confirma a recusa de `UPDATE` com `42501`.
- **`auth_attempt`** mantém `UPDATE`, mas a justificativa mudou: o código nunca faz `UPDATE` nela, e o privilégio é exigido pelo `FOR UPDATE SKIP LOCKED` da purga (`limits.py:44-48`). A sonda executa a purga como papel de execução.
- **`app_user`** já tinha `UPDATE`, necessário para o `FOR UPDATE NOWAIT` (`auth.py:117`, `app.py:206`). A sonda passa.
- `effective_chunk_decision` e `index_ack` (`ON CONFLICT DO UPDATE`, `repository.py:280`, `:553`), `ingestion_reservation` (`ON CONFLICT DO NOTHING` em `:345`, que só exige `INSERT`, além de `FOR UPDATE`), `reconciliation_job` e `document_request` (incluindo `FOR UPDATE OF r SKIP LOCKED` junto com `procrastinate_jobs`) já estavam certos. A justificativa de cada uma foi registrada.

A sonda R2 é mais forte que a R1. Ela aplicou as **migrações reais** (`training_lineage.migrate(engine, 'head')`, cabeça 0008) com o papel de migração não superusuário. Depois aplicou a matriz R2 e conferiu no catálogo que as 33 tabelas têm decisão, que o papel de execução não é dono de nada, não tem `TRUNCATE`/`TRIGGER`/`REFERENCES` e tem `EXECUTE` exatamente nas 10 funções da Procrastinate. Arquivo: `sonda-privilegios-pg17-r2.txt`, que traz a saída literal e o SQL aplicado.

Duas falhas na preparação da sonda ficaram registradas como aconteceram. A primeira inserção em `chat_turn` violou um CHECK de formato do JSON, por erro meu no dado, e por isso os dois primeiros upserts de `chat_continuation` falharam com `23503`. Com um `chat_turn` válido, os upserts passaram.

**Limite**: a sonda executa à mão as instruções SQL do código. A jornada completa da aplicação conectada como papel de execução (cenário 2 do DEP-BD-001) continua **Não executado** e fica para a T-033/T-035.

## Achado 2 — backup e restauração (design §1–§4, §8–§10)

| Ponto da revisão | Correção | Onde | Status |
| --- | --- | --- | --- |
| O contêiner `backup` não tem o socket do Docker e não pode parar o `worker` | A orquestração vai para o host: `infra/backup/backup-host.sh`, chamado por `training-backup.timer`, roda `stop worker`, depois `run --rm backup`, depois `start worker` (com `trap`). O contêiner só lida com dados e continua sem o socket. Dar o socket a ele foi registrado como alternativa rejeitada (root no host) | design §1, §3, §9, Alternativas | Passou (inspeção) |
| `qdrant` em `depends_on` | `backup` depende de `app-postgres` e `qdrant` (`service_healthy`) | design §3 | Passou (inspeção) |
| `IMAGE_TAG` nas variáveis para o `manifest.json` | `IMAGE_TAG` entra nas variáveis do `backup` e numa linha nova de interpolação do compose, onde é obrigatória e usada nas quatro imagens | design §4 | Passou (inspeção) |
| Restauração do Qdrant pelo caminho real suportado, conferido na documentação oficial | Snapshot **por coleção** (`POST /collections/{c}/snapshots`, `GET …/{nome}`, `DELETE …/{nome}`), restaurado por `POST /collections/{c}/snapshots/upload?priority=snapshot`, com o arquivo no campo multipart `snapshot`. O `priority=snapshot` é o que a documentação exige numa coleção nova. Também registrados: a regra de compatibilidade (mesma versão secundária ou a seguinte, conferida pelo `restaurar.sh` contra o `manifest.json`); os caminhos descartados `recover` com `file://`, `--snapshot <arquivo>:<coleção>` na partida e o snapshot completo, que só se restaura por `--storage-snapshot` na partida | design §9 | Passou (inspeção contra `qdrant.tech/documentation/snapshots/`, lida em 2026-12-02) |
| `DELETE` do snapshot depois do download | `DELETE /collections/{c}/snapshots/{nome}` num `trap`, executado também quando o download falha | design §9, passo 2.2 | Passou (inspeção) |
| Imagem do backup com as ferramentas que o script usa | Imagem própria `…/backup`, construída por `infra/backup/Dockerfile` sobre a mesma `postgres:17.x-alpine` do `app-postgres` e pelo mesmo digest (`pg_dump`/`pg_restore`/`psql` com a versão principal do servidor), mais `curl` e `jq` por `apk` com versão fixada. Usuário `70:70`. O CI passa a construir quatro imagens | design §1, §2, §3, §10 | Passou (inspeção) |

Ajustes que vêm junto:

- A ordem do backup passou a ser **Qdrant antes do Postgres**, como segunda proteção. O código confirma que a ingestão confirma os chunks no Postgres antes de escrever o ponto no Qdrant e grava o `index_ack` depois (`training_ingestion/protocol.py`, leitura dos chunks persistidos → `index.upsert` → `record_index_ack`). Assim, todo ponto do snapshot tem o chunk no dump.
- O `pg_dump` roda sem parar a `api`, porque o instantâneo transacional do dump é consistente.
- `pg_restore --no-owner --no-acl --exit-on-error --single-transaction`: os grants vêm do `migrate`, não do dump. A consequência correspondente da ADR-0020 foi atualizada.
- O diretório de backup do host fica com dono `70:70` e modo 0700. A retenção é configurável por `BACKUP_KEEP_DAILY`/`BACKUP_KEEP_WEEKLY`. Há uma nota de disco sobre o espaço dobrado durante o snapshot.

## Notas da revisão

- **21 MiB × ADR-0019**: no Caddy, `21MB` é decimal (21 000 000 bytes), e a ADR-0019 diz 21 MiB. O design passa a `max_size 21MiB`, coerente com a ADR e acima dos 20 MiB (20 971 520 bytes) do envio.
- **Imagem do backup**: tratada no achado 2.

## Arquivos alterados nesta rodada

- `docs/adr/0020-papeis-banco.md`: §2 (matriz com justificativa e as duas regras do Postgres) e Consequências (restauração com `--no-acl`).
- `governanca/mudancas/2026-12-01-deploy-producao/design.md`: §1, §2, §3, §4, §6, §8, §9, §10, Alternativas.
- `evidencias/T-032/inspecao.md`: nota R2 e linha do DEP-BD-001, cenário 2.
- `evidencias/T-032/sonda-privilegios-pg17-r2.txt`, `evidencias/T-032/correcoes-r2.md` (novos); `evidencias/T-032/validador.txt` (reexecutado).

A sonda usou um contêiner `postgres:17.11-alpine` descartável, com porta só no loopback, já removido.

## O que continua pendente (não muda com esta rodada)

- A matriz definitiva em `infra/postgres/grants.sql` e a jornada completa com o papel de execução: T-033/T-035.
- Executar de fato o backup e a restauração, e medir o RTO: T-033/T-035.
- Ponto de entrada de operador para a reconciliação do índice. Se a comparação `index_ack` × pontos da T-035 encontrar diferença, ela precisa de um caminho de reparo. Com o worker parado no backup, nenhuma diferença é esperada.
