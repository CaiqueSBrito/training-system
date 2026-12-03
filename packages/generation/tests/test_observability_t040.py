"""T-040/G3: casos novos antes do produto; dublês só nas fronteiras externas."""
import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from google.adk.agents import BaseAgent
from google.adk.events import Event
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from test_chat_integration import qdrant_url, sandbox, run  # fixtures reais descartáveis


ENV = {'LANGFUSE_HOST': 'http://localhost:39999', 'LANGFUSE_PUBLIC_KEY': 'pk-t040',
       'LANGFUSE_SECRET_KEY': 'sk-t040-sensitive', 'LANGFUSE_TRACING_ENVIRONMENT': 'test'}
CONTENT = 'DOCUMENTO-SENSIVEL-T040'
PROMPT = 'SYSTEM-PROMPT-SENSIVEL-T040'


@pytest.fixture
def tracing(monkeypatch):
    import training_observability.setup as setup
    import training_observability.production as production
    from opentelemetry.sdk.trace import TracerProvider
    shutdowns = []
    original_shutdown = TracerProvider.shutdown
    def shutdown(provider):
        shutdowns.append(provider)
        return original_shutdown(provider)
    monkeypatch.setattr(TracerProvider, 'shutdown', shutdown)
    memory = InMemorySpanExporter()
    monkeypatch.setattr(setup, 'build_langfuse_otlp_exporter', lambda config: memory)
    original = setup.configure_observability
    handles = []
    def configure(**kwargs):
        handle = original(**kwargs)
        handles.append(handle)
        return handle
    monkeypatch.setattr(production, 'configure_observability', configure)
    return NS(memory=memory, handles=handles, shutdowns=shutdowns)


@pytest.mark.parametrize('enabled', [False, True])
def test_helper_provider_export_and_shutdown(tracing, enabled):
    from training_observability import production_tracer_provider, manual_span
    with production_tracer_provider(ENV if enabled else {}) as provider:
        with manual_span('E1', tracer_provider=provider):
            pass
        provider.force_flush()
        assert bool(tracing.handles) is enabled
        if enabled:
            assert provider is tracing.handles[0].tracer_provider
            assert len(tracing.memory.get_finished_spans()) == 1
        else:
            assert not tracing.memory.get_finished_spans()
    assert tracing.shutdowns.count(provider) == 1


def test_incomplete_configuration_is_rejected_without_secret(tracing):
    from training_observability import production_tracer_provider, ObservabilityConfigError
    with pytest.raises(ObservabilityConfigError) as error:
        with production_tracer_provider({'LANGFUSE_SECRET_KEY': ENV['LANGFUSE_SECRET_KEY']}):
            pytest.fail('configuração parcial aceita')
    assert ENV['LANGFUSE_SECRET_KEY'] not in str(error.value)


@pytest.mark.parametrize('enabled', [False, True])
def test_actual_chat_completes_and_exports_only_when_enabled(sandbox, tracing, enabled):
    from training_observability import production_tracer_provider
    from training_generation.chat import ChatPipeline
    box = sandbox
    with production_tracer_provider(ENV if enabled else {}) as provider:
        box.pipeline = ChatPipeline(box.engine, box.apis, box.index, box.embeddings,
                                    box.pipeline.reranker, tracer_provider=provider)
        result = run(box)
        assert result.status.value == 'ok'
        assert len(result.itens) == 1
        provider.force_flush()
        spans = tracing.memory.get_finished_spans()
        assert bool(spans) is enabled
        if enabled:
            assert any(s.name == 'chat_turn' for s in spans)
            assert all('A membrana celular' not in str(s.attributes) for s in spans)


class PrivateAgent(BaseAgent):
    async def _run_async_impl(self, ctx):
        yield Event(invocation_id=ctx.invocation_id, author=self.name,
                    content=types.Content(role='model', parts=[types.Part(text=CONTENT)]))


def test_adk_masks_content_preserves_hierarchy_and_identifiers(tracing):
    from training_observability import production_tracer_provider, chat_turn_span
    with production_tracer_provider(ENV) as provider:
        async def execute():
            sessions = InMemorySessionService()
            await sessions.create_session(app_name='t040', user_id='owner', session_id='session')
            runner = Runner(app_name='t040', agent=PrivateAgent(name='private_agent'), session_service=sessions)
            with chat_turn_span('turn-t040', user_id='owner', session_id='session', tracer_provider=provider):
                events = [e async for e in runner.run_async(user_id='owner', session_id='session',
                    new_message=types.Content(role='user', parts=[types.Part(text=PROMPT + CONTENT + ENV['LANGFUSE_SECRET_KEY'])]))]
            assert len(events) == 1
        asyncio.run(execute())
        provider.force_flush()
        spans = tracing.memory.get_finished_spans()
        root = next(s for s in spans if s.name == 'chat_turn')
        invocation = next(s for s in spans if s.name == 'invocation [t040]')
        agent = next(s for s in spans if s.name == 'agent_run [private_agent]')
        assert invocation.parent.span_id == root.context.span_id
        assert agent.parent.span_id == invocation.context.span_id
        assert len({s.context.trace_id for s in spans}) == 1
        assert root.attributes['user.id'] == 'owner'
        assert root.attributes['session.id'] == 'session'
        assert 'turn-t040' in str(root.attributes)
        assert invocation.attributes['user.id'] == 'owner'
        assert invocation.attributes['session.id'] == 'session'
        for span in spans:
            attrs = dict(span.attributes)
            assert not any(k.startswith(('llm.input_messages', 'llm.output_messages')) for k in attrs)
            for key in ('input.value', 'output.value'):
                assert key not in attrs or attrs[key] == '__REDACTED__'
            for secret in (CONTENT, PROMPT, ENV['LANGFUSE_SECRET_KEY']):
                assert secret not in str(attrs)


@pytest.mark.parametrize('enabled', [False, True])
def test_api_uses_shared_provider_and_closes_it(monkeypatch, tmp_path, tracing, enabled):
    import training_api.chat_runtime as runtime
    import training_generation as generation
    import training_ingestion.indexing as indexing
    import training_llm as llm
    import training_retrieval as retrieval
    import qdrant_client
    from google import genai
    from training_generation.settings import GenerationSettings
    env = tmp_path / 'empty.env'
    env.write_text('')
    monkeypatch.setattr(llm, 'read_settings', lambda path: {'CHAT_RERANKER_CALIBRATION': 'cal', **(ENV if enabled else {})})
    settings = NS(gemini_api_key='test', retry=NS(), timeout_seconds=1)
    monkeypatch.setattr(GenerationSettings, 'from_env', lambda path: settings)
    monkeypatch.setattr(llm.ModelSettings, 'from_env', lambda path: NS(qdrant_url='http://localhost', qdrant_api_key=None))
    monkeypatch.setattr(runtime, 'create_engine', Mock(return_value=Mock()))
    monkeypatch.setattr(qdrant_client, 'QdrantClient', Mock(return_value=Mock()))
    monkeypatch.setattr(llm, 'GeminiModels', Mock(return_value=Mock()))
    monkeypatch.setattr(genai, 'Client', Mock(return_value=Mock()))
    monkeypatch.setattr('training_llm.retry.client_http_options', lambda *args: None)
    monkeypatch.setattr(indexing, 'IndexingPipeline', Mock(return_value=Mock()))
    monkeypatch.setattr(indexing, 'QdrantIndex', Mock(return_value=Mock()))
    monkeypatch.setattr(retrieval, 'LocalReranker', Mock())
    service = Mock()
    monkeypatch.setattr(generation, 'GenerationService', service)
    obj = runtime.ChatRuntime('postgresql://localhost/test', str(env),
        api_settings=NS(chat_pool_size=1, chat_pool_timeout_seconds=1, chat_qdrant_timeout_seconds=1))
    try:
        assert service.call_args.kwargs['tracer_provider'] is obj.provider
        assert obj.factory(progress=None).provider is obj.provider
        if enabled:
            assert obj.provider is tracing.handles[-1].tracer_provider
        else:
            assert not tracing.handles
    finally:
        obj.close()
    assert tracing.shutdowns.count(obj.provider) == 1


@pytest.mark.parametrize('enabled', [False, True])
def test_cli_uses_shared_provider_and_closes_it(monkeypatch, tmp_path, tracing, enabled):
    import training_generation.cli as cli
    from google import genai
    env = tmp_path / 'cli.env'
    env.write_text('\n'.join(f'{k}={v}' for k, v in ENV.items()) if enabled else '')
    for key in ENV:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.delenv('LANGFUSE_BASE_URL', raising=False)
    monkeypatch.setattr(cli.GenerationSettings, 'from_env', lambda path: NS(max_items=20, gemini_api_key='test', retry=None, timeout_seconds=1))
    monkeypatch.setattr(cli, 'create_lineage_engine', Mock(return_value=Mock()))
    processor = Mock()
    processor.index.settings.embedding_key = 'key'
    monkeypatch.setattr(cli.IndexingPipeline, 'from_env', lambda path: processor)
    monkeypatch.setattr(genai, 'Client', Mock(return_value=Mock()))
    monkeypatch.setattr('training_llm.retry.client_http_options', lambda *args: None)
    monkeypatch.setattr(cli, 'LocalReranker', lambda path: NS(manifest={}, manifest_sha256='hash'))
    service = Mock()
    monkeypatch.setattr(cli, 'GenerationService', service)
    providers = []
    class Pipeline:
        def __init__(self, *args, **kwargs):
            providers.append(kwargs['tracer_provider'])
            self.last_execution = {}
            self.reranker = args[4]
        async def run(self, *args, **kwargs):
            return NS(status=NS(value='ok'), model_dump_json=lambda: '{"status":"ok"}')
    monkeypatch.setattr(cli, 'ChatPipeline', Pipeline)
    assert cli.main(['--owner', 'owner', '--session', 'session', '--version', 'v', '--message', CONTENT,
                     '--calibration', 'cal', '--env-file', str(env)]) == 0
    provider = providers[0]
    assert service.call_args.kwargs['tracer_provider'] is provider
    assert tracing.shutdowns.count(provider) == 1
    assert bool(tracing.handles) is enabled
    if enabled:
        assert provider is tracing.handles[-1].tracer_provider


@pytest.mark.parametrize('enabled', [False, True])
@pytest.mark.parametrize('fail', [False, True])
def test_worker_provider_lifecycle(monkeypatch, tmp_path, tracing, enabled, fail):
    import training_worker.cli as cli
    import training_worker.reconciliation as reconciliation
    from training_observability import manual_span
    env = tmp_path / 'worker.env'
    env.write_text('\n'.join(f'{k}={v}' for k, v in ENV.items()) if enabled else '')
    for key in ENV:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.delenv('LANGFUSE_BASE_URL', raising=False)
    providers = []
    class App:
        owns_lineage_engine = True
        lineage_engine = Mock()
        @asynccontextmanager
        async def open_async(self):
            yield self
        async def run_worker_async(self, **kwargs):
            with manual_span('worker_ingestion', tracer_provider=providers[0]):
                pass
            if fail:
                raise RuntimeError('worker test failure')
    def create(settings, *, tracer_provider):
        providers.append(tracer_provider)
        return App()
    async def recover(app):
        pass
    monkeypatch.setattr(cli, 'create_worker_app', create)
    monkeypatch.setattr(reconciliation, 'recover_stalled_reconciliation', recover)
    if fail:
        with pytest.raises(RuntimeError):
            asyncio.run(cli.serve(NS(env_file=str(env)), once=True))
    else:
        asyncio.run(cli.serve(NS(env_file=str(env)), once=True))
    assert tracing.shutdowns.count(providers[0]) == 1
    assert bool(tracing.handles) is enabled
    if enabled:
        assert providers[0] is tracing.handles[-1].tracer_provider
        assert any(s.name == 'worker_ingestion' for s in tracing.memory.get_finished_spans())


def test_host_without_credentials_stays_off(tracing):
    from training_observability import production_tracer_provider
    with production_tracer_provider({'LANGFUSE_HOST': ENV['LANGFUSE_HOST']}) as provider:
        assert not tracing.handles
        assert not provider._active_span_processor._span_processors


@pytest.mark.parametrize('fail', [False, True])
def test_actual_worker_job_uses_provider_without_raw_exception(monkeypatch, tracing, fail):
    from contextlib import contextmanager
    from uuid import uuid4
    import training_worker.jobs as jobs
    from training_observability import production_tracer_provider
    functions = {}
    class App:
        def task(self, **kwargs):
            def decorate(fn):
                functions[kwargs['name']] = fn
                return fn
            return decorate
        def periodic(self, **kwargs):
            return lambda fn: fn
    class Engine:
        @contextmanager
        def begin(self):
            if fail:
                raise ValueError(CONTENT + ENV['LANGFUSE_SECRET_KEY'])
            yield object()
    monkeypatch.setattr(jobs, 'DocumentRequestRepository', lambda conn: NS(claim=lambda *a, **k: None))
    with production_tracer_provider(ENV) as provider:
        jobs.register_jobs(App(), Engine(), NS(), tracer_provider=provider)
        context = NS(job=NS(id=42, attempts=0))
        if fail:
            with pytest.raises(jobs.JobPersistenceFailure):
                functions[jobs.TAREFA_INGESTAO](context, request_id=str(uuid4()))
        else:
            functions[jobs.TAREFA_INGESTAO](context, request_id=str(uuid4()))
        provider.force_flush()
        span = next(s for s in tracing.memory.get_finished_spans() if s.name == 'worker_ingestion')
        assert span.attributes['training.job.id'] == 42
        assert span.attributes.get('training.job.failed', False) is fail
        assert CONTENT not in str(span.attributes)
        assert ENV['LANGFUSE_SECRET_KEY'] not in str(span.attributes)
        assert not span.events
