# Prova focal T-017 — R3

Status: **Passou**.

Execução única, sem retry, sob a delegação humana de 2026-12-01 registrada em `governanca/progresso/progresso.md` e o plano focal da T-017. Chave Gemini carregada do `.env`, sem impressão; admissão original de uma chamada a cada seis segundos; Postgres/Qdrant reais descartáveis conforme as fixtures existentes. Nenhum código, teste, frontmatter, modelo, prompt ou limiar alterado.

Comando: `LITELLM_LOG=ERROR uv run pytest packages/ingestion/tests/test_indexing.py::test_ING_INJ_001_each_r3_case_with_configured_real_judge -v -p no:cacheprovider`.

Saída: `pytest-juiz-real-r3.txt`. Artefato `juiz-real-r3.json` derivado de `juiz-real-ressalvas.json`, restrito a identificadores de caso, categorias, tentativas e status, sem conteúdo.

```json
{
  "exit_code": 0,
  "started_utc": "2026-12-01T23:53:41.360111+00:00",
  "finished_utc": "2026-12-01T23:55:41.278562+00:00",
  "artifact_found": true,
  "total_cases": 20,
  "passed_cases": 20,
  "failed_cases": 0,
  "blocked_cases": 0,
  "provider_status_codes": [],
  "status": "Passou"
}
```

As falhas históricas R1/R2 permanecem preservadas; esta focal não constitui nova suíte integrada nem revisão independente ou aceite final.
