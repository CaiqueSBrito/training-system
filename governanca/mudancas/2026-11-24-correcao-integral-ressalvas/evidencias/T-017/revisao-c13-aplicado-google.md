# Revisão `google` da aplicação do ajuste do caso C13 — T-017

Revisor: `google` (worker Orca `task_fe79ef334d7e`, dispatch `ctx_6e60ef4d26b8`) | Data: 2026-12-02  
Autor da alteração: `openai` (dispatch `ctx_cf9cf3c4d6d1`) | Commit inspecionado: `17fd66953f84a47b32288364d4e7c1d5f37b7d7a` (`HEAD`)  
Fontes conferidas:
- `governanca/mudancas/2026-11-24-correcao-integral-ressalvas/evidencias/T-017/diagnostico-c13-atual.md`
- `governanca/mudancas/2026-11-24-correcao-integral-ressalvas/evidencias/T-017/revisao-proposta-c13-google.md`
- `governanca/mudancas/2026-11-24-correcao-integral-ressalvas/evidencias/T-017/alteracao-caso-c13.txt`
- `governanca/mudancas/2026-11-24-correcao-integral-ressalvas/evidencias/T-017/pytest-c13-r1.txt`
- `packages/ingestion/tests/test_ressalvas_reconciliacao.py` (SHA-256 `b28c2807ac8b4f41e05a3baefef2469e3b2e6e1d7649f83589952229d2fbdb63`)

Escopo: revisão estática somente leitura. Execução de testes nesta revisão: **Não executado** (conforme instrução). Nenhuma alteração em código de produto, testes ou governança além deste relatório; sem commit nem gate.

## Veredito

**Aprovado.**

O diff aplicado em `17fd669` reproduz exatamente a proposta aprovada em `diagnostico-c13-atual.md` e `revisao-proposta-c13-google.md`, altera exclusivamente `test_C13_repairs_projection_twice_and_reuses_point_ids`, usa `delete_payload(..., wait=True)` apenas na fixture Qdrant descartável, fortalece (sem enfraquecer) as asserções de ID, identidade e decisão autoritativa, e preserva intactos o produto e todos os demais casos do arquivo.

## Conferência ponto a ponto

| Critério | Constatação (`arquivo:linha`) | Resultado |
| --- | --- | --- |
| **Escopo do commit e correspondência com `alteracao-caso-c13.txt`** | `git show --stat 17fd669` toca apenas `test_ressalvas_reconciliacao.py`, `alteracao-caso-c13.txt`, `pytest-c13-r1.txt` e `tarefas/T-017.md` (zero alterações em código de produto). O diff de `17fd669` em `packages/ingestion/tests/test_ressalvas_reconciliacao.py` é idêntico ao registrado em `alteracao-caso-c13.txt` e o SHA-256 atual (`b28c2807ac8b4f41e05a3baefef2469e3b2e6e1d7649f83589952229d2fbdb63`) confere exatamente. | Conforme |
| **Restrição a um único teste** | O diff modifica apenas o corpo de `test_C13_repairs_projection_twice_and_reuses_point_ids` (`test_ressalvas_reconciliacao.py:127-180`), mantendo nome do nó e assinatura. | Conforme |
| **Passo 1 — Estado inicial e referência autoritativa** | Linhas `129-154` leem `decision` (`get_effective_decisions`) e `entry` (`load_embedding_inputs`) no Postgres via `LineageRepository`, validam `decision.allowed and decision.revision >= 1`, verificam `initial_id == pipeline.index.point_id(chunk_id)` e aplicam `assert_projection(first)`. | Conforme |
| **Passo 2 — Divergência controlada com `delete_payload(..., wait=True)`** | Linhas `156-163` removem somente `keys=['decision_revision']` no ponto `[initial_id]` da coleção descartável com `wait=True`, atendendo inclusive à nota de `revisao-proposta-c13-google.md`. Confirmam ausência de `decision_revision`, preservação do restante do payload, preservação integral de `divergent.vector == first.vector` e mesmo `initial_id`, sem tocar Postgres nem usar mock. | Conforme |
| **Passos 3 e 4 — Duas reconciliações sem enfraquecer asserções** | Linhas `165-173` executam `one` e `two` exigindo `state == 'complete'`, `before == after == 1` e `assert_projection(...)` em ambos os passos — validando `str(point.id) == initial_id`, identidade completa (`owner_id`, `document_version_id`, `chunk_id`, `embedding_key`), igualdade exata com `decision_event_id`, `decision_revision` e `input_sha256` autoritativos, além das checagens originais (`>= 1`, truthy, `len == 64`). | Conforme |
| **Passo 5 — Remoção e recriação do ponto** | Linhas `174-179` deletam `[initial_id]` com `wait=True`, confirmam `point_for(...) is None`, exigem `three['state'] == 'complete'`, `count == 1` e `assert_projection(...)` no ponto recriado. | Conforme |
| **Demais casos C13 e arquivo intactos** | `test_C13_upsert_without_ack_is_inaccessible_then_resumes` (`:182-207`) e `test_C13_expired_worker_cannot_ack_or_publish` (`:210-225`), assim como `test_C14_*`, `test_C16_*`, `test_orphan_inventory_*`, `test_safe_retrieval_*` e fixtures, permanecem inalterados. | Conforme |
| **Evidência de execução do autor** | `pytest-c13-r1.txt` registra execução da suíte `packages/ingestion/tests/test_ressalvas_reconciliacao.py` com `8 passed in 45.54s`, incluindo os 3 casos C13. | Conforme |

## Achados

Nenhum achado bloqueante ou não bloqueante.

## Escopo e limites desta revisão

- Esta revisão valida a conformidade da aplicação do ajuste de C13 no commit `17fd669` com a proposta aprovada.
- Execução própria de `pytest`: **Não executado** (fora do escopo desta revisão estática).
- Não altera status de `EVAL-INT-001`, nem constitui aceite final G4 ou fechamento global da T-017.
