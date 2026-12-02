"""Local OpenTelemetry collector for the single T-038 CLI run; no model interception."""
import json
import os
from pathlib import Path

if os.environ.get('T038_E7_EVIDENCE'):
    from opentelemetry import trace
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult

    class E7EvidenceExporter(SpanExporter):
        def export(self, spans):
            allowed = {'training.retrieval_run_id', 'training.neighbor_sources',
                       'training.neighbor_chunk_ids', 'training.neighbor_seed_ids',
                       'training.context_token_budget', 'training.context_tokens', 'mode'}
            with Path(os.environ['T038_E7_EVIDENCE']).open('a', encoding='utf-8') as stream:
                for span in spans:
                    if span.name == 'E7_context':
                        stream.write(json.dumps({'name': span.name,
                            'attributes': {k: v for k, v in span.attributes.items() if k in allowed}},
                            ensure_ascii=False) + '\n')
            return SpanExportResult.SUCCESS

        def shutdown(self):
            pass  # synchronous file writes; no transport or background resources

    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(E7EvidenceExporter()))
    trace.set_tracer_provider(provider)
