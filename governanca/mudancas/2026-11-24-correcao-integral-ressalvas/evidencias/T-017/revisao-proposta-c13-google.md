# Revisão `google` da proposta de ajuste do caso C13 — T-017

Revisor: `google` (worker Orca `task_1c8884a1b3b7`, dispatch `ctx_483f8bc5c84d`) | Data: 2026-12-02  
Proposta revisada: `governanca/mudancas/2026-11-24-correcao-integral-ressalvas/evidencias/T-017/diagnostico-c13-atual.md` (autor `openai`, dispatch `ctx_f81245c71a91`).  
Fontes conferidas: `governanca/mudancas/2026-11-24-correcao-integral-ressalvas/contratos.md`, `delta.md` (`ING-REP-001`), `casos.md` (`C13`), `docs/adr/0015-canonico-decisoes-indice.md`, `packages/ingestion/tests/test_ressalvas_reconciliacao.py:127-145`, `packages/ingestion/src/training_ingestion/protocol.py:180-245`, `reconciliation.py:117-200` e `indexing.py:145-168`.  
Escopo: revisão estática somente leitura. Nenhuma alteração em produto, testes ou casos; sem execução de serviços, testes, chamadas pagas ou gates; sem commit.

## Veredito

**Aprovado (proposta tecnicamente consistente; alteração do caso segue pendente do gate cabível).**

A proposta preserva integralmente a intenção do caso C13 (`ING-REP-001`) sem enfraquecer nenhuma asserção — pelo contrário, reforça a verificação de identidade, metadados autoritativos e reuso de ID — e evita corromper o contrato do fluxo de ingestão durável.

## Conferência contratual e técnica

| Ponto avaliado | Constatação (`arquivo:linha`) | Resultado |
| --- | --- | --- |
| **Diagnóstico: produto × linha 130 de C13** | `contratos.md:33` exige no payload do Qdrant `owner_id`, `document_version_id`, `chunk_id`, `embedding_key`, `decision_event_id`/`revision` e `input_sha256`; `docs/adr/0015-canonico-decisoes-indice.md:13,15-16` exige decisão completa e projeção reparável por revisão; `protocol.py:221-225` grava esses campos no primeiro upsert e os valida em `projection._verify_batch` (`reconciliation.py:191-195`) antes de `record_index_ack` e `publish_ready`. `ING-REP-001` (`delta.md:67-70`) exige reconciliar ponto ausente ou divergente, sem exigir que uma ingestão saudável produza divergência. Assim, `test_ressalvas_reconciliacao.py:130` (`'decision_revision' not in first.payload` logo após `ingest()`) está contratualmente desatualizada; alterar o produto quebraria `contratos.md:33` e `_verify_batch`. | Conforme |
| **Passo 1 — Validação do payload inicial consistente** | Conferir ponto inicial existente, `str(first.id) == pipeline.index.point_id(chunk_id)` e igualdade exata de `decision_event_id`, `decision_revision` (`>= 1`) e `input_sha256` contra `EffectiveChunkDecision` e `EmbeddingInputRecord` lidos do `LineageRepository` (mesmo `owner` e `embedding_key` da fixture) é mais forte que a asserção original e valida diretamente `contratos.md:33` e `indexing.py:145-168`. | Conforme |
| **Passo 2 — Remoção deliberada de `decision_revision` só na fixture real** | Remover apenas `decision_revision` no Qdrant descartável com confirmação síncrona (`wait=True`) e reler o ponto confirmando ausência do campo, mesmo ID e mesma identidade (`owner_id`, `document_version_id`, `chunk_id`, `embedding_key`) sem tocar Postgres, produto ou decisão histórica corresponde exatamente ao arranjo previsto em `casos.md:32` (*"alterar payload"* em serviços descartáveis reais) e impede que as reconciliações virem no-op sobre projeção já válida. | Conforme |
| **Passos 3 e 4 — Duas reconciliações e reuso de ID** | Exigir `state == 'complete'`, igualdade exata com os valores autoritativos guardados (em vez de apenas `>= 1`, truthy e `len == 64`), identidade completa, `str(point.id) == initial_id` e `before == after == 1` fortalece `test_ressalvas_reconciliacao.py:132-141`. Não exigir imutabilidade de `generation`/`job`/`ack` timestamps ou zero chamadas de embedding é tecnicamente correto, pois `reconciliation.py:117-149` renova job/geração e reexecuta upsert de forma idempotente. | Conforme |
| **Passo 5 — Remoção e recriação do ponto** | Verificar ausência antes do reparo, exigir `state == 'complete'` na terceira reconciliação, recuperar o ponto pelo `initial_id` e conferir contagem `1`, identidade e metadados restaurados fortalece `test_ressalvas_reconciliacao.py:142-144` (que hoje verifica apenas `count == 1`). | Conforme |

## Achados

Nenhum achado bloqueante.

- **Nota de implementação (não bloqueante):** ao aplicar o passo 2 após o gate cabível, usar remoção explícita apenas da chave (`client.delete_payload(collection_name=..., keys=['decision_revision'], points=[initial_id], wait=True)`) garante que os vetores (`dense` e `bm25`) e demais campos do payload permaneçam intactos antes da primeira reconciliação.

## Pendências de governança (inalteradas por esta revisão)

- A alteração do caso aprovado `packages/ingestion/tests/test_ressalvas_reconciliacao.py` permanece **pendente do gate cabível** (autorização para alterar caso congelado) e não foi aplicada.
- Esta revisão aprova apenas a proposta estática; o status executável de `C13` / `ING-REP-001` continua inalterado até autorização, aplicação e execução real contra Postgres e Qdrant descartáveis.
