"""Testes offline (sem chamadas LLM/rede/BGE) do adaptador RetrievalService (E5-E7) no runner RAGAS (T-036)."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from training_contracts.comum import BloomLevel, Intent, RetrievalMode
from training_contracts.linhagem import (
    ChunkRecord,
    RetrievalCandidate,
    RetrievalRunRecord,
)
from training_retrieval import RetrievalResult, RetrievalScope, RetrievalSettings

from evals.runner_ressalvas import (
    DEFAULT_DATASET_PATH,
    DEFAULT_RERANKER_CALIBRATION_PATH,
    EvalBlockedError,
    EvalConfigError,
    EvalJudgeConfig,
    EvalThresholds,
    RetrievalCaseRecord,
    RetrievalServiceAdapter,
    RetrievedChunkRef,
    build_arg_parser,
    execute_scope_ingestion_and_retrieval,
    load_dataset_spec,
    main,
    run_ragas_evaluation,
)


REPO_ROOT = Path(__file__).resolve().parents[2]
T015_EVIDENCE_DIR = (
    REPO_ROOT
    / "governanca"
    / "mudancas"
    / "2026-11-24-correcao-integral-ressalvas"
    / "evidencias"
    / "T-015"
)
BASELINE_V101_PATH = T015_EVIDENCE_DIR / "baseline-inicial-v1.0.1.json"
CALIBRATION_V101_PATH = T015_EVIDENCE_DIR / "calibracao-real-v1.0.1.json"
APPROVAL_REF_V101 = (
    "governanca/mudancas/2026-11-24-correcao-integral-ressalvas/"
    "evidencias/T-015/aprovacao-calibracao.md"
)


class _DummyReranker:
    def __init__(self, cutoff: float = 0.48544316837251245) -> None:
        self.cutoff = cutoff
        self.manifest_sha256 = "f" * 64

    def score(self, queries: list[str], chunks: list[ChunkRecord]) -> list[float]:
        return [0.95 for _ in chunks]


class _FakeMetric:
    def __init__(self, value_by_case: dict[str, float] | float) -> None:
        self._value = value_by_case

    async def ascore(
        self,
        *,
        user_input: str,
        reference: str,
        retrieved_contexts: list[str],
    ) -> Any:
        if isinstance(self._value, dict):
            for key, val in self._value.items():
                if key in user_input:
                    return SimpleNamespace(value=val)
            return SimpleNamespace(value=1.0)
        return SimpleNamespace(value=self._value)


def _build_records_from_dataset(spec: Any) -> list[RetrievalCaseRecord]:
    records: list[RetrievalCaseRecord] = []
    for idx, case in enumerate(spec.cases, start=1):
        context_text = " ".join(case.expected_evidence_substrings) + f" [ctx-{idx}]"
        text_hash = sha256(context_text.encode("utf-8")).hexdigest()
        chunk_ref = RetrievedChunkRef(
            chunk_id=f"chunk-{idx}",
            document_version_id=f"ver-{case.doc_id}",
            canonical_id=f"canon-{case.doc_id}",
            section_path=tuple(case.expected_section_paths[0]),
            start_offset=0,
            end_offset=len(context_text),
            text_sha256=text_hash,
            decision_event_id=f"dec-{idx}",
            decision_revision=1,
            input_sha256="b" * 64,
            span_ids=(f"span-{idx}",),
            span_section_paths=tuple(case.expected_section_paths),
            mapping_status="exact",
        )
        records.append(
            RetrievalCaseRecord(
                case_id=case.case_id,
                doc_id=case.doc_id,
                document_version_id=f"ver-{case.doc_id}",
                canonical_id=f"canon-{case.doc_id}",
                retrieved_contexts=(context_text,),
                retrieved_chunks=(chunk_ref,),
                retrieval_metadata={
                    "backend": "retrieval_service",
                    "retrieval_run_id": f"retrieval-test-{idx}",
                    "mode": "consulta",
                    "cutoff": 0.48544316837251245,
                    "reranker_manifest_sha256": "f" * 64,
                    "candidates_count": 3,
                    "selected_count": 1,
                },
            )
        )
    return records


def test_default_reranker_calibration_path_points_to_versioned_t018_artifact() -> None:
    expected = REPO_ROOT / "packages" / "retrieval" / "calibration" / "bge-v1.json"
    assert DEFAULT_RERANKER_CALIBRATION_PATH == expected
    assert DEFAULT_RERANKER_CALIBRATION_PATH.is_file()


def test_retrieval_service_adapter_fails_closed_on_missing_or_corrupted_calibration(
    tmp_path: Path,
) -> None:
    fake_processor = SimpleNamespace(index=object(), model_client=object())
    missing = tmp_path / "nao-existe.json"
    with pytest.raises(EvalBlockedError, match="calibração"):
        RetrievalServiceAdapter(
            engine=object(),
            processor=fake_processor,
            reranker_calibration_path=missing,
        )

    corrupted = tmp_path / "corrompido.json"
    corrupted.write_text('{"version": 1, "status": "Falhou"}', encoding="utf-8")
    with pytest.raises(EvalBlockedError, match="calibração"):
        RetrievalServiceAdapter(
            engine=object(),
            processor=fake_processor,
            reranker_calibration_path=corrupted,
        )


def test_retrieval_service_adapter_builds_expected_plan_classification_scope_and_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec, _ = load_dataset_spec(DEFAULT_DATASET_PATH)
    case = spec.cases[0]
    captured: dict[str, Any] = {}

    class _FakeRetrievalService:
        def __init__(
            self,
            engine: Any,
            index: Any,
            model_client: Any,
            reranker: Any,
            *,
            chat_turn_id: str,
            settings: RetrievalSettings | None = None,
            tracer_provider: Any = None,
        ) -> None:
            captured["init"] = {
                "engine": engine,
                "index": index,
                "model_client": model_client,
                "reranker": reranker,
                "chat_turn_id": chat_turn_id,
                "settings": settings,
            }

        def retrieve(
            self,
            owner_id: str,
            plan: Any,
            classification: Any,
            scope: RetrievalScope,
            count: int,
        ) -> RetrievalResult:
            captured["retrieve"] = {
                "owner_id": owner_id,
                "plan": plan,
                "classification": classification,
                "scope": scope,
                "count": count,
            }
            chunk = ChunkRecord(
                chunk_id="chunk-e5-1",
                document_version_id="ver-bio",
                text="texto autorizado",
                section_path=list(case.expected_section_paths[0]),
                page=1,
                start_offset=0,
                end_offset=16,
                chunker_version="struct-v1",
                injection_flagged=False,
            )
            run = RetrievalRunRecord(
                retrieval_run_id="retrieval-fake-1",
                chat_turn_id=captured["init"]["chat_turn_id"],
                modo=RetrievalMode.CONSULTA,
                cutoff=0.48544316837251245,
                candidates=[
                    RetrievalCandidate(
                        chunk_id="chunk-e5-1",
                        rrf_score=0.5,
                        rerank_score=0.92,
                        selected=True,
                    )
                ],
            )
            return RetrievalResult(
                context=None,
                chunks=[chunk],
                run=run,
                allocations=[],
                continuation={"version": 1, "binding": "x", "used_chunk_ids": ["chunk-e5-1"], "remaining": 0},
            )

    monkeypatch.setattr("training_retrieval.RetrievalService", _FakeRetrievalService)

    fake_engine = object()
    fake_index = object()
    fake_model = object()
    fake_processor = SimpleNamespace(index=fake_index, model_client=fake_model)
    dummy_reranker = _DummyReranker()

    adapter = RetrievalServiceAdapter(
        engine=fake_engine,
        processor=fake_processor,
        reranker=dummy_reranker,
        candidate_limit=50,
        top_n=spec.retrieval_top_k,
    )
    owner_versions = ("ver-bio", "ver-sys", "ver-sec")
    result = adapter.retrieve_case(case, owner_document_version_ids=owner_versions)

    assert len(result.chunks) == 1
    assert captured["init"]["engine"] is fake_engine
    assert captured["init"]["index"] is fake_index
    assert captured["init"]["model_client"] is fake_model
    assert captured["init"]["reranker"] is dummy_reranker
    assert captured["init"]["chat_turn_id"].endswith(case.case_id)
    assert captured["init"]["settings"] == RetrievalSettings(
        candidate_limit=50, top_n=spec.retrieval_top_k
    )

    call = captured["retrieve"]
    assert call["owner_id"] == case.owner_id
    assert call["plan"].objetivos == [case.user_input]
    assert call["plan"].consultas == [case.user_input]
    assert call["plan"].bloom_level == BloomLevel.COMPREENDER
    assert call["classification"].intencao == Intent.GERAR_FLASHCARDS
    assert call["classification"].modo == RetrievalMode.CONSULTA
    assert call["classification"].escopo is None
    assert call["scope"] == RetrievalScope(document_version_ids=owner_versions, section_prefix=())
    assert call["count"] == spec.retrieval_top_k


def test_execute_scope_ingestion_and_retrieval_rejects_unknown_backend() -> None:
    spec, _ = load_dataset_spec(DEFAULT_DATASET_PATH)
    with pytest.raises(EvalConfigError, match="retrieval_backend"):
        execute_scope_ingestion_and_retrieval(
            spec,
            dataset_dir=DEFAULT_DATASET_PATH.parent,
            engine=object(),
            processor=SimpleNamespace(index=object(), model_client=object()),
            retrieval_backend="desconhecido",  # type: ignore[arg-type]
        )


def test_execute_scope_ingestion_and_retrieval_with_retrieval_service_populates_records_and_fails_closed_when_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec, _ = load_dataset_spec(DEFAULT_DATASET_PATH)

    class _FakeIngestor:
        def __init__(self, engine: Any, *, parser: Any, config: Any, processor: Any) -> None:
            pass

        def ingest(self, doc_path: Path, owner_id: str, *, document_id: str) -> Any:
            return SimpleNamespace(
                version=SimpleNamespace(document_version_id=f"ver-{document_id}")
            )

    class _FakeReconciler:
        def __init__(self, engine: Any, processor: Any) -> None:
            pass

        def reconcile_version(self, owner_id: str, version_id: str) -> dict[str, Any]:
            return {"state": "complete"}

    class _FakeConn:
        def __enter__(self) -> _FakeConn:
            return self

        def __exit__(self, *args: Any) -> None:
            return None

    class _FakeEngine:
        def connect(self) -> _FakeConn:
            return _FakeConn()

    case_by_id = {c.case_id: c for c in spec.cases}

    class _FakeRepo:
        def __init__(self, conn: Any) -> None:
            pass

        def get_canonical_for_version(self, owner_id: str, version_id: str) -> Any:
            return SimpleNamespace(canonical_id=f"canon-{version_id}")

        def list_canonical_spans(self, owner_id: str, canonical_id: str) -> list[Any]:
            doc_id = canonical_id.removeprefix("canon-ver-")
            spans: list[Any] = []
            for case in spec.cases:
                if case.doc_id == doc_id:
                    for idx, sp in enumerate(case.expected_section_paths):
                        spans.append(
                            SimpleNamespace(
                                span_id=f"span-{case.case_id}-{idx}",
                                section_path=list(sp),
                            )
                        )
            return spans

        def get_effective_decisions(self, owner_id: str, chunk_ids: list[str]) -> dict[str, Any]:
            return {
                cid: SimpleNamespace(decision_event_id=f"dec-{cid}", revision=2)
                for cid in chunk_ids
            }

        def load_embedding_inputs(
            self, owner_id: str, chunk_ids: list[str], *, embedding_key: str
        ) -> dict[str, Any]:
            return {cid: SimpleNamespace(input_sha256="c" * 64) for cid in chunk_ids}

        def load_chunk_provenance(self, owner_id: str, chunk_ids: list[str]) -> dict[str, Any]:
            out: dict[str, Any] = {}
            for cid in chunk_ids:
                case_id = cid.removeprefix("chunk-")
                case = case_by_id[case_id]
                out[cid] = SimpleNamespace(
                    canonical_id=f"canon-ver-{case.doc_id}",
                    span_ids=[f"span-{case_id}-{i}" for i in range(len(case.expected_section_paths))],
                    mapping_status="exact",
                )
            return out

    seen_scopes: list[tuple[str, ...]] = []
    return_empty = False

    class _FakeAdapter:
        def __init__(self, engine: Any, processor: Any, **kwargs: Any) -> None:
            self.reranker = _DummyReranker()

        def retrieve_case(
            self,
            case: Any,
            *,
            owner_document_version_ids: tuple[str, ...],
            count: int | None = None,
        ) -> RetrievalResult:
            seen_scopes.append(tuple(owner_document_version_ids))
            if return_empty:
                run = RetrievalRunRecord(
                    retrieval_run_id="retrieval-empty",
                    chat_turn_id=f"eval-{case.case_id}",
                    modo=RetrievalMode.CONSULTA,
                    cutoff=0.48544316837251245,
                    candidates=[],
                )
                return RetrievalResult(None, [], run, [], {"version": 1})
            text = " ".join(case.expected_evidence_substrings)
            chunk = ChunkRecord(
                chunk_id=f"chunk-{case.case_id}",
                document_version_id=f"ver-{case.doc_id}",
                text=text,
                section_path=list(case.expected_section_paths[0]),
                page=1,
                start_offset=0,
                end_offset=len(text),
                chunker_version="struct-v1",
                injection_flagged=False,
            )
            run = RetrievalRunRecord(
                retrieval_run_id=f"retrieval-{case.case_id}",
                chat_turn_id=f"eval-{case.case_id}",
                modo=RetrievalMode.CONSULTA,
                cutoff=0.48544316837251245,
                candidates=[
                    RetrievalCandidate(
                        chunk_id=chunk.chunk_id,
                        rrf_score=0.4,
                        rerank_score=0.91,
                        selected=True,
                    )
                ],
            )
            return RetrievalResult(None, [chunk], run, [], {"version": 1})

    monkeypatch.setattr("training_ingestion.Ingestor", _FakeIngestor)
    monkeypatch.setattr("training_ingestion.DoclingParser", lambda: object())
    monkeypatch.setattr("training_ingestion.reconciliation.Reconciler", _FakeReconciler)
    monkeypatch.setattr("training_lineage.LineageRepository", _FakeRepo)
    monkeypatch.setattr("evals.runner_ressalvas.RetrievalServiceAdapter", _FakeAdapter)

    processor = SimpleNamespace(
        index=SimpleNamespace(settings=SimpleNamespace(embedding_key="gemini-embedding-2@3072@fmt-v1")),
        model_client=object(),
    )

    records = execute_scope_ingestion_and_retrieval(
        spec,
        dataset_dir=DEFAULT_DATASET_PATH.parent,
        engine=_FakeEngine(),
        processor=processor,
        retrieval_backend="retrieval_service",
    )

    assert len(records) == len(spec.cases)
    expected_versions = tuple(f"ver-{doc.doc_id}" for doc in spec.documents)
    assert all(scope == expected_versions for scope in seen_scopes)
    for rec in records:
        assert rec.retrieval_metadata is not None
        assert rec.retrieval_metadata["backend"] == "retrieval_service"
        assert rec.retrieval_metadata["mode"] == "consulta"
        assert rec.retrieval_metadata["cutoff"] == 0.48544316837251245
        assert rec.retrieval_metadata["selected_count"] == 1
        assert rec.retrieved_chunks[0].mapping_status == "exact"

    return_empty = True
    with pytest.raises(EvalBlockedError, match="RetrievalService"):
        execute_scope_ingestion_and_retrieval(
            spec,
            dataset_dir=DEFAULT_DATASET_PATH.parent,
            engine=_FakeEngine(),
            processor=processor,
            retrieval_backend="retrieval_service",
        )


def test_run_ragas_evaluation_retrieval_service_compatible_with_real_baseline_v101(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec, dataset_sha = load_dataset_spec(DEFAULT_DATASET_PATH)
    baseline_report = json.loads(BASELINE_V101_PATH.read_text(encoding="utf-8"))
    calibration_report = json.loads(CALIBRATION_V101_PATH.read_text(encoding="utf-8"))

    judge_config = EvalJudgeConfig.from_mapping(
        {
            "EVAL_JUDGE_MODEL": baseline_report["manifest"]["judge_model"],
            "OPENROUTER_API_KEY": "sk-or-offline-test-only",
        }
    )
    thresholds = EvalThresholds(
        approved_by_human=True,
        approval_ref=APPROVAL_REF_V101,
    )
    records = _build_records_from_dataset(spec)

    # Caso 1: sem queda -> Passou
    monkeypatch.setattr(
        "evals.runner_ressalvas.build_ragas_judge_And_metrics",
        lambda cfg, client=None: (
            object(),
            {
                "context_precision_with_reference": _FakeMetric(1.0),
                "context_recall": _FakeMetric(1.0),
            },
        ),
    )
    passed_report = run_ragas_evaluation(
        dataset_spec=spec,
        dataset_sha256=dataset_sha,
        judge_config=judge_config,
        retrieval_records=records,
        thresholds=thresholds,
        calibration_report=calibration_report,
        require_calibration=True,
        baseline_report=baseline_report,
        retrieval_backend="retrieval_service",
    )
    assert passed_report["status"] == "Passou"
    assert passed_report["retrieval_backend"] == "retrieval_service"
    assert passed_report["global_pipeline_success"] is False
    assert passed_report["not_applicable_metrics"]["faithfulness"]["status"] == "Não se aplica"
    assert passed_report["baseline_diff"]["status"] == "Passou"
    assert passed_report["baseline_diff"]["baseline_run_id"] == "ragas-run-b647f4ac987c"
    assert passed_report["case_results"][0]["retrieval_metadata"]["backend"] == "retrieval_service"

    # Caso 2: queda acima da margem de 0.02 -> Falhou
    monkeypatch.setattr(
        "evals.runner_ressalvas.build_ragas_judge_And_metrics",
        lambda cfg, client=None: (
            object(),
            {
                "context_precision_with_reference": _FakeMetric(0.95),
                "context_recall": _FakeMetric(1.0),
            },
        ),
    )
    failed_report = run_ragas_evaluation(
        dataset_spec=spec,
        dataset_sha256=dataset_sha,
        judge_config=judge_config,
        retrieval_records=records,
        thresholds=thresholds,
        calibration_report=calibration_report,
        require_calibration=True,
        baseline_report=baseline_report,
        retrieval_backend="retrieval_service",
    )
    assert failed_report["status"] == "Falhou"
    assert failed_report["baseline_diff"]["status"] == "Falhou"
    assert failed_report["baseline_diff"]["metric_diffs"]["context_precision_with_reference"]["passed"] is False


def test_cli_accepts_retrieval_backend_and_forwards_to_isolated_runner(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    parser = build_arg_parser()
    defaults = parser.parse_args([])
    assert defaults.retrieval_backend == "safe_retriever"
    assert defaults.reranker_calibration == DEFAULT_RERANKER_CALIBRATION_PATH

    parsed = parser.parse_args(
        [
            "--execute",
            "--retrieval-backend",
            "retrieval_service",
            "--reranker-calibration",
            str(DEFAULT_RERANKER_CALIBRATION_PATH),
        ]
    )
    assert parsed.retrieval_backend == "retrieval_service"
    assert parsed.reranker_calibration == DEFAULT_RERANKER_CALIBRATION_PATH

    with pytest.raises(SystemExit):
        parser.parse_args(["--retrieval-backend", "invalido"])

    captured: dict[str, Any] = {}

    def _fake_isolated(**kwargs: Any) -> dict[str, Any]:
        captured.update(kwargs)
        return {"status": "Passou", "retrieval_backend": kwargs["retrieval_backend"]}

    monkeypatch.setattr(
        "evals.runner_ressalvas.EvalJudgeConfig.from_env",
        classmethod(
            lambda cls, env_file=".env": EvalJudgeConfig.from_mapping(
                {
                    "EVAL_JUDGE_MODEL": "openrouter/openai/gpt-6.1-sol",
                    "OPENROUTER_API_KEY": "sk-or-offline-test-only",
                }
            )
        ),
    )
    monkeypatch.setattr(
        "evals.runner_ressalvas.execute_isolated_evaluation_or_calibration",
        _fake_isolated,
    )

    out_file = tmp_path / "out.json"
    rc = main(
        [
            "--execute",
            "--approval-ref",
            APPROVAL_REF_V101,
            "--calibration-report",
            str(CALIBRATION_V101_PATH),
            "--baseline-report",
            str(BASELINE_V101_PATH),
            "--retrieval-backend",
            "retrieval_service",
            "--output",
            str(out_file),
        ]
    )
    assert rc == 0
    assert captured["retrieval_backend"] == "retrieval_service"
    assert captured["reranker_calibration_path"] == DEFAULT_RERANKER_CALIBRATION_PATH
    assert json.loads(out_file.read_text(encoding="utf-8"))["retrieval_backend"] == "retrieval_service"
