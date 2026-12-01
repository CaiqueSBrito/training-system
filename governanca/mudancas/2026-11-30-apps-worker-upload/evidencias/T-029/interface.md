# T-029 — interface e casos propostos para G3

Status: **Não executado** (produto). Casos novos preparados antes das rotas;
G3 depende do coordenador/humano. Fonte: proposta, delta, design §§3–4, 10–12,
contratos `training_contracts.documentos` e interface/classificação da T-028.
A referência do dispatch a “design §6” corresponde ao envio descrito no §4 do
arquivo atual; o §6 atual trata das tentativas do worker.

## HTTP

`POST /documents`: corpo bruto, sem multipart. `X-File-Name` contém o nome com
percent-encoding UTF-8; decodificação estrita seguida de `normalizar_nome_arquivo`.
`Content-Type` não decide o formato. Dono exclusivamente da sessão, mesmo com
owner_id em query ou cabeçalho. Ordem: sessão (401), CSRF da sessão (403), tamanho
declarado (413), nome (400), pré-checagem de taxa (429), leitura limitada, formato
pelo conteúdo (415), transação com trava por dono e nova checagem de taxa, 202.

Resposta 202: `DocumentoPedido`, com `pedido_id` UUID, `nome_arquivo`, `formato`
(pdf/docx/markdown), `tamanho_bytes`, `estado="pendente"`, `motivo=null`,
`document_version_id=null`, `criado_em` e `atualizado_em` com timezone.
`RecusaEnvio` é o corpo direto de 400/413/415/429: `{"motivo":"<código>"}`.
401/403 seguem autenticação/CSRF existentes. Erro de banco/enfileiramento: 500 ou
503, sem sucesso parcial; bytes, pedido e job não podem sobreviver ao rollback.

`GET /documents`: sessão obrigatória; `ListaDocumentos` (`documentos`, até 100,
mais recentes primeiro), só do dono, inclusive lista vazia. `GET /documents/{id}`:
`DocumentoPedido` do dono; 404 idêntico (status e corpo) para outro dono e UUID
inexistente. Os cinco estados são pendente, processando, pronto, recusado e falhou;
pronto inclui versão; recusado/falhou incluem somente motivo categórico aprovado.
Nenhuma resposta de estado inclui bytes, dono, hash, job, traceback ou trecho.
As respostas de documentos usam `Cache-Control: no-store`, incluindo recusas e
404, para impedir cache de estado privado. OpenAPI declara os contratos reais.

## Limites e atomicidade

`ApiSettings`: `documents_max_bytes=20971520`, `documents_max_per_window=10`,
`documents_window_seconds=3600`, `documents_max_active_per_owner=2`,
`documents_max_uploads_in_flight=4` (nomes do design §12, configuráveis).
Content-Length acima de 20 MiB recusa sem chamar receive. Sem tamanho declarado
(chunked), acumula até o teto + 1 e para sem pedir a cauda. O teto exato é aceito.
Sessão/CSRF e pré-checagem de taxa não leem o arquivo. O limite global de corpos
em voo (503 com Retry-After) permanece no design para construção; não é cenário
novo dos cinco requisitos deste G3.

10 aceitos na última hora bloqueiam o 11º (`limite_de_envios`); 2 pendentes ou
processando bloqueiam o terceiro (`ingestoes_simultaneas`). Terminais não contam
como ativos; pedidos fora da janela e pedidos de outro dono não contam na janela.
A transação usa o engine síncrono existente, `lock_owner`, `check_limits`,
`enqueue_ingestion` e `DocumentRequestRepository.create`, com a mesma conexão.
Job todo na fila documentos, task training.documentos.ingerir_pedido, somente
request_id nos argumentos; lock/queueing_lock document_request:<uuid>.
Nenhum worker é importado ou executado pela API ou pelos testes desta fase.

## Casos propostos

Arquivos novos: `apps/api/tests/test_api_documentos.py` e
`apps/api/tests/api_documentos_support.py`; fixtures canônicas existentes são
somente importadas/usadas, sem alteração. Cada caso usa banco test_api_* real,
criado de template0, migrado até head e removido no finally. Auth, CSRF,
contratos, repositórios e fila reais. Nenhum dublê de modelo é necessário.

| Requisito | Casos (sufixo pytest, incluindo parametrizações) |
| --- | --- |
| DOC-ENV-001 | accepts_content_and_commits_request_bytes_job (4: Markdown/md e markdown, PDF, DOCX; nome Unicode normalizado e owner forjado ignorado); requires_session (6, compartilhado EST); csrf_without_effect (3); queue_insert_failure_rolls_back (restrição CHECK real no banco descartável); auth_precedes_body (2); invalid_filename (5); openapi_contracts |
| DOC-ENV-002 | limit_before_reading_tail (Content-Length/chunked, receive medido); exact_limit_is_accepted; configurable (teto 32 bytes) |
| DOC-ENV-003 | rejects_content_without_writes (6: executável, divergências extensão/conteúdo, vazio, UTF-8 inválido, bomba DOCX declarada); accepts_content_and_commits_request_bytes_job comprova formatos aceitos apesar do Content-Type falso |
| DOC-LIM-001 | tenth_allowed_eleventh_rejected; two_active_block_third (3); window_and_owner_isolation; concurrent_same_owner_serialized; precheck_does_not_read_body; configurable |
| DOC-EST-001 | get_states_categorical_and_private (8, cinco estados e motivos injeção/formato/pacote/erro/transitório); list_only_owner_ordered; other_owner_and_missing_same_404; empty_list; list_maximum_100; requires_session; openapi_contracts |

Estado pronto sem worker: fixture cria uma versão real com FK, sem fingir uma
execução de ingestão. Estados são preparados pelas funções reais create/claim/
finish; não provam processamento. Para janela expirada, somente no banco
exclusivo, fixture altera datas com gatilho de imutabilidade temporariamente
desabilitado em transação separada. Falha na fila é restrição SQL real, não mock.
O cliente ASGI instrumenta receive/send como transporte e envia cookies reais.
Concorrência executa duas requisições HTTP simultâneas no loop real da app.

O cenário de DOCX que termina recusado após descompressão real pertence à T-028
(`worker_refuses_before_ingestion`, já existente); esta fase sem worker cobre a
rejeição barata por tamanhos declarados e a leitura HTTP do estado recusado com
motivo pacote_excede_limites. Não se alega processamento nem prova ponta a ponta.

## Execução desta fase

Saída única em `g3-falhando.txt`; hashes finais em `g3-casos.txt`.
Status esperado dos casos: **Falhou**, por rotas ausentes (404, ou ausência no
OpenAPI), não por coleta/fixture/ambiente. Isso não aprova G3 nem prova produto.
Sem implementação de rotas, dependência nova, commit ou alteração de frontmatter.

Resultado observado em 2026-12-01: **Falhou**, `51 failed in 17.54s`, exit 1,
comando único `uv run pytest apps/api/tests/test_api_documentos.py -q --tb=short`.
49 casos falharam no status HTTP (404 de rota ausente), um no no-store ausente
no 404 genérico e um na ausência de /documents no OpenAPI. Não houve erro de
coleta ou de fixture; inclusive as preparações reais dos cinco estados, da
janela expirada, dos 101 pedidos e da falha SQL na fila concluíram antes da
asserção HTTP. As asserções posteriores ao primeiro erro ainda não foram
executadas e não são apresentadas como provadas. Aviso de chat indisponível por
configuração aparece no lifespan; estes casos não chamam chat/modelos e esse
aviso não causou falha de setup. Validador final: **Passou** (`validador.txt`).

Contagem com sobreposição por requisito: DOC-ENV-001 22; DOC-ENV-002 4;
DOC-ENV-003 10; DOC-LIM-001 8; DOC-EST-001 19. Total distinto: 51 casos.
Hashes referem-se exatamente aos dois arquivos executados; não foram alterados
após essa execução. Implementação, prova integrada com worker e G4:
**Não executado**, fora desta fase. Próximo passo: aprovação G3 desses hashes.
