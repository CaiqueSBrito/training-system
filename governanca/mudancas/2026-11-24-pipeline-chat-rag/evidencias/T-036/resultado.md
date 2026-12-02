# T-036 — Comparação RAGAS do `RetrievalService` (E5–E7) contra a linha de base (`ragas-run-b647f4ac987c`)

- **Tarefa**: `T-036` (`2026-11-24-pipeline-chat-rag`)
- **Requisito**: `RAG-REC-001` (bloqueio da `T-018`)
- **Papel / Provedor**: `avaliacao-observabilidade` / `google` (worker `antigravity`, dispatch `ctx_4145ccb54ab0`)
- **Status exato da comparação RAGAS (`RAG-REC-001`)**: **`Falhou`**

---

## 1. Resumo da implementação do adaptador e testes offline

1. **Testes offline escritos primeiro** em `evals/tests/test_ressalvas_retrieval_service_adapter.py` (evidência em `pytest-adaptador-offline.txt`):
   - Verificam o contrato de `RetrievalServiceAdapter` (`SearchPlan`, `Classification(intencao=GERAR_FLASHCARDS, modo=CONSULTA)`, `RetrievalScope` com todas as versões do mesmo `owner_id` sem vazar `case.doc_id`, `RetrievalSettings(candidate_limit=50, top_n=dataset_spec.retrieval_top_k)`).
   - Verificam falha fechada (`EvalBlockedError`) quando o artefato versionado de calibração do cross-encoder (`packages/retrieval/calibration/bge-v1.json`) está ausente ou corrompido, e quando o `RetrievalService` retorna 0 chunks acima do corte.
   - Verificam compatibilidade de manifesto e diff com a baseline real `ragas-run-b647f4ac987c` e a calibração real `ragas-calib-0fd37cd1aae7` (casos `Passou` e `Falhou`), além da interface CLI `--retrieval-backend` / `--reranker-calibration`.
   - Resultado: **7 passed** (100% offline, sem chamadas LLM/rede/BGE). Os 16 testes pré-existentes de `evals/tests/test_ressalvas_runner.py` também passaram integralmente.
2. **Adaptador no runner** (`evals/runner_ressalvas.py`):
   - Adicionados `RetrievalServiceAdapter`, `--retrieval-backend {safe_retriever,retrieval_service}` (padrão preservado: `safe_retriever`) e `--reranker-calibration` (padrão: `packages/retrieval/calibration/bge-v1.json`).
   - Dataset (`ressalvas-recuperacao-segura-v1` `1.0.1`), juiz (`openrouter/openai/gpt-6.1-sol`), prompts RAGAS, protocolo de calibração, limiares aprovados, `EvaluationManifest` e baseline histórica foram preservados intactos.

---

## 2. Protocolo da execução real única

- **Execução única, sem retry**:
  ```bash
  uv run executar-avaliacao-ressalvas --execute \
    --retrieval-backend retrieval_service \
    --reranker-calibration "packages/retrieval/calibration/bge-v1.json" \
    --approval-ref "governanca/mudancas/2026-11-24-correcao-integral-ressalvas/evidencias/T-015/aprovacao-calibracao.md" \
    --calibration-report "governanca/mudancas/2026-11-24-correcao-integral-ressalvas/evidencias/T-015/calibracao-real-v1.0.1.json" \
    --baseline-report "governanca/mudancas/2026-11-24-correcao-integral-ressalvas/evidencias/T-015/baseline-inicial-v1.0.1.json" \
    --output "governanca/mudancas/2026-11-24-pipeline-chat-rag/evidencias/T-036/comparacao-retrieval-service-v1.0.1.json"
  ```
- **Ambiente**: sandbox descartável isolada (PostgreSQL temporário + container Qdrant descartável `qdrant/qdrant:v1.20.2`, ambos removidos no teardown sem resíduos; `GEMINI_API_KEY` e `OPENROUTER_API_KEY` lidas de `.env` sem impressão).
- **Manifesto da execução candidata**:
  - `run_id`: `ragas-run-69786238dac9` (`timestamp_utc`: `2026-12-01T23:59:36.027816+00:00`)
  - `baseline_run_id`: `ragas-run-b647f4ac987c`
  - `calibration_run_id`: `ragas-calib-0fd37cd1aae7` (`calibration_manifest_sha256`: `9e173ba9d7da1321893c19e21114791482d996b36167393ddeb00501f2ffdbaa`)
  - `dataset_id` / `dataset_version`: `ressalvas-recuperacao-segura-v1` / `1.0.1` (`dataset_sha256`: `8f0d3582ffca643727089879959982f25c87387b56db93fb2a95f1ce339bae8d`)
  - `judge_model`: `openrouter/openai/gpt-6.1-sol` (`judge_config_sha256`: `971ac792457900a8fbb8a8919004be7028e5600c53bf52bb88845194c282f099`)
  - `calibration_protocol_sha256`: `949611f9d1aac119b6331a04ee4f2996f46773def03f7b9256ddbd87e5861955`
  - `reranker`: `BAAI/bge-reranker-v2-m3` (`cutoff: 0.48544316837251245`, `manifest_sha256: 65e0ac016c6fe7baecf5e7c043d3c18aae073ecf8da3ab5c173f1012057b2d7b`)

---

## 3. Diff por métrica (`baseline` vs `RetrievalService`)

| Métrica | Baseline (`ragas-run-b647f4ac987c`, `SafeRetriever`) | Candidato (`ragas-run-69786238dac9`, `RetrievalService`) | Delta | Limiar aprovado (média / queda máx. / piso caso) | Status |
| --- | ---: | ---: | ---: | --- | --- |
| `context_precision_with_reference` | `1.0000` (`0.9999999999333333`) | `1.0000` (`0.999999999925`) | `-0.0000` (`-8.33e-12`) | `>= 0.80` / `-0.02` / `>= 0.65` | **Passou** |
| `context_recall` | `1.0000` (`1.0`) | `0.9167` (`0.9166666666666666`) | **`-0.0833`** | `>= 0.85` / `-0.02` / `>= 0.75` | **Falhou** |
| `deterministic_provenance_hit_rate` | `1.0000` (`1.0`) | `1.0000` (`1.0`) | `0.0000` | `== 1.00` / `0.00` / `== 1.00` | **Passou** |
| `faithfulness` | `Não se aplica` | `Não se aplica` | — | Escopo sem geração (`E8`); `global_pipeline_success: false` | **Não se aplica** |

**Violações e regressões registradas pelo runner**:
- `context_recall: baseline=1.0000, candidato=0.9167, delta=-0.0833, limiar=0.8500` (excede a queda máxima permitida de `0.02` em relação à baseline).
- `EVAL-RES-004: context_recall=0.5000 < piso_caso=0.7500` (abaixo do piso individual aprovado).

---

## 4. Detalhamento por caso (`EVAL-RES-001` a `EVAL-RES-006`)

| Caso | Doc | Chunks selecionados (`RetrievalService` vs `SafeRetriever`) | `context_precision_with_reference` | `context_recall` | Proveniência determinística | Status do caso |
| --- | --- | --- | ---: | ---: | --- | --- |
| `EVAL-RES-001` | `doc-bio-001` | 2 vs 3 | `1.0000` (`0.99999999995`) | `1.0000` | `exact` (`true`) | Passou |
| `EVAL-RES-002` | `doc-bio-001` | 2 vs 3 | `1.0000` (`0.99999999995`) | `1.0000` | `exact` (`true`) | Passou |
| `EVAL-RES-003` | `doc-sys-001` | 1 vs 3 | `1.0000` (`0.9999999999`) | `1.0000` | `exact` (`true`) | Passou |
| `EVAL-RES-004` | `doc-sys-001` | **1 vs 3** | `1.0000` (`0.9999999999`) | **`0.5000`** | `exact` (`true`) | **Falhou** |
| `EVAL-RES-005` | `doc-sec-001` | 2 vs 3 | `1.0000` (`0.99999999995`) | `1.0000` | `exact` (`true`) | Passou |
| `EVAL-RES-006` | `doc-sec-001` | 2 vs 3 | `1.0000` (`0.9999999999`) | `1.0000` | `exact` (`true`) | Passou |

### Causa observada em `EVAL-RES-004`

- Na baseline (`SafeRetriever`, `top_k=3` sem corte de cross-encoder), `EVAL-RES-004` recuperou 3 chunks, incluindo tanto o bloco `(1252, 1852)` quanto o bloco curto subsequente `(1852, 1946)` da subseção `Autoridade da Linhagem e Reconciliação Idempotente`, obtendo `context_recall = 1.0000`.
- No `RetrievalService` (`modo=consulta`, `cutoff=0.48544316837251245`), apenas 1 chunk `(1252, 1852)` (`rerank_score = 0.9945`) ficou acima do corte calibrado do BGE; o chunk complementar `(1852, 1946)` foi filtrado pelo corte. Como a referência de `EVAL-RES-004` exige duas afirmações (uma coberta pelo primeiro chunk e outra pelo bloco complementar de revalidação), o juiz `openrouter/openai/gpt-6.1-sol` atribuiu `context_recall = 0.5000` (`< 0.7500`), reduzindo o `context_recall` agregado para `0.9167` (`delta = -0.0833`, acima da queda máxima permitida de `0.02`).
- Conforme o protocolo de avaliação guiada (`governanca/instrucoes/avaliacao-guiada.md`), o resultado é registrado fielmente como **`Falhou`**, sem retry e sem alterar dataset, juiz, limiares ou `packages/retrieval`. Qualquer ajuste de recuperação/corte ou aceite da regressão depende do coordenador/humano e do papel `rag-backend`.

---

## 5. Artefatos gerados em `evidencias/T-036/`

- `pytest-adaptador-offline.txt`: prova offline dos 7 testes novos do adaptador (`evals/tests/test_ressalvas_retrieval_service_adapter.py`).
- `preflight.json`: pré-flight determinístico sem chamadas LLM (`blockers: []`).
- `comparacao-retrieval-service-v1.0.1.json`: relatório completo e sanitizado da execução única `ragas-run-69786238dac9` com `baseline_diff` contra `ragas-run-b647f4ac987c`.
- `validador.txt`: saída de `uv run validar-governanca`.
- `artefatos-sha256.txt`: hashes SHA-256 dos artefatos de evidência e arquivos editados.
