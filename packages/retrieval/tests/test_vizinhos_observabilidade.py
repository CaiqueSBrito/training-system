"""Explicit E7 neighborhood provenance using the existing OpenTelemetry API."""
import json

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from training_retrieval import RetrievalService, RetrievalSettings, RetrievalScope

from test_vizinhos_subsecao import neighbors, engine, qdrant_url, SeedScores, PLAN, QUERY


def test_E7_records_exact_neighbor_seed_pairs(engine, neighbors):
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    a, b, c = neighbors.group[:3]
    try:
        result = RetrievalService(engine, neighbors.index, neighbors.model, SeedScores({b.chunk_id: .9}),
            chat_turn_id='turn-t038-telemetry', settings=RetrievalSettings(), tracer_provider=provider).retrieve(
                'neighbors-owner', PLAN, QUERY,
                RetrievalScope((neighbors.versions[0].version.document_version_id,)), 8)
        span = next(s for s in exporter.get_finished_spans() if s.name == 'E7_context')
        assert json.loads(span.attributes['training.neighbor_sources']) == [
            {'chunk_id': a.chunk_id, 'seed_chunk_id': b.chunk_id},
            {'chunk_id': c.chunk_id, 'seed_chunk_id': b.chunk_id}]
        assert span.attributes['training.retrieval_run_id'] == result.run.retrieval_run_id
        assert span.attributes['training.context_tokens'] <= 8192
    finally:
        provider.shutdown()
