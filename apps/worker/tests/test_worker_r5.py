"""T-028 R5: regressões de revisão, escritas antes das correções."""
from dataclasses import replace
import errno
import json
from pathlib import Path
import resource
import sys

import psycopg
import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from training_contracts.documentos import EstadoPedido, MotivoPedido, FormatoDocumento
from training_ingestion.protocol import IngestionStageError
from training_worker.config import WorkerSettings

from test_worker_documentos import product, create_request, execute, assert_terminal, request_row, content_exists, CONTENT

FIXTURES = Path('packages/ingestion/tests/fixtures')


def profile_parse(filename):
    from training_ingestion import DoclingParser
    path = Path(filename)
    result = DoclingParser().parse(path.read_bytes(), path.name, 'memory-profile')
    values = {}
    for line in Path('/proc/self/status').read_text().splitlines():
        key, _, value = line.partition(':')
        if key in {'VmPeak','VmHWM','VmData','VmSize','VmRSS'}:
            values[key+'_bytes'] = int(value.split()[0])*1024
    return dict(format=path.suffix, spans=len(result.spans), codepoints=len(result.text),
                peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024, **values)


def raise_raw_error(kind):
    errors = {
        'pg': psycopg.OperationalError('private-detail'),
        'sql': OperationalError('private-query', {}, RuntimeError('private-detail')),
        'connection': ConnectionError('private-detail'),
        'timeout': TimeoutError('private-detail'),
        'eio': OSError(errno.EIO, 'private-detail'),
        'enospc': OSError(errno.ENOSPC, 'private-detail'),
        'eagain': OSError(errno.EAGAIN, 'private-detail'),
        'emfile': OSError(errno.EMFILE, 'private-detail'),
        'enfile': OSError(errno.ENFILE, 'private-detail'),
        'enoent': FileNotFoundError(errno.ENOENT, 'private-detail'),
    }
    raise errors[kind]


@pytest.mark.parametrize('kind,category,retryable', [
    ('pg','storage',True),('sql','storage',True),('connection','storage',True),
    ('timeout','timeout',True),('eio','storage',True),('enospc','storage',True),
    ('eagain','storage',True),('emfile','storage',True),('enfile','storage',True),
    ('enoent','internal',False),
])
def test_R5_child_preserves_raw_error_table(database, kind, category, retryable):
    from training_worker.isolation import run_bounded
    with pytest.raises(IngestionStageError) as raised:
        run_bounded('test_worker_r5:raise_raw_error', (kind,), WorkerSettings(database_url=database.url))
    assert raised.value.category == category and raised.value.retryable is retryable
    assert 'private' not in str(raised.value)


@pytest.mark.parametrize('suffix,format', [('pdf',FormatoDocumento.PDF),('docx',FormatoDocumento.DOCX)])
def test_R5_real_formats_reach_ready_in_default_child(database, isolated_index, product, suffix, format):
    data = (FIXTURES/f'study.{suffix}').read_bytes()
    request, job = create_request(database, data=data, filename=f'study.{suffix}', format=format)
    execute(product, request, job)
    row = assert_terminal(database, request, 'pronto', data=data)
    with database.connect() as conn:
        assert conn.scalar(text("SELECT phase FROM ingestion_reservation WHERE document_version_id=:v"), {'v': row['document_version_id']}) == 'ready'
        assert conn.scalar(text('SELECT count(*) FROM index_ack')) > 0
    assert isolated_index[0].count(isolated_index[1]).count > 0


@pytest.mark.parametrize('operation', ['transient', 'finish', 'exhausted'])
def test_R5_fenced_execution_returns_without_retry(database, isolated_index, product, monkeypatch, operation):
    from training_lineage.documentos import DocumentRequestRepository
    import training_worker.jobs as jobs
    request, job = create_request(database)
    # Uma execução nova do MESMO job cerca a antiga no banco real, durante a fase
    # externa. O dublê limita-se ao provedor de embeddings via fábrica de teste.
    from test_worker_documentos import ExternalModels
    import training_ingestion.indexing as indexing
    # A corrida é feita no subprocesso durante a chamada externa de modelo.
    monkeypatch.setenv('R5_REQUEST', str(request))
    monkeypatch.setenv('R5_JOB', str(job))
    monkeypatch.setenv('R5_DATABASE', database.url.render_as_string(hide_password=False))
    monkeypatch.setenv('R5_FAILURE', operation)
    monkeypatch.setattr(indexing, 'GeminiModels', FencingModels)
    if operation == 'exhausted':
        # Simula outra tentativa antes de o encerramento esgotado tentar gravar.
        with database.begin() as conn:
            DocumentRequestRepository(conn).claim(request, job_id=job, attempt=9)
        execute(product, request, job, 8)
    else:
        execute(product, request, job, 0)
    row = request_row(database, request)
    assert row['state'] == 'processando' and row['attempt'] > (8 if operation == 'exhausted' else 0)
    assert content_exists(database, request)


from test_worker_documentos import ExternalModels
class FencingModels(ExternalModels):
    def embed_document(self, *args):
        import os
        from uuid import UUID
        from sqlalchemy import create_engine
        from training_lineage.documentos import DocumentRequestRepository
        engine = create_engine(os.environ['R5_DATABASE'], hide_parameters=True)
        try:
            with engine.begin() as conn:
                DocumentRequestRepository(conn).claim(UUID(os.environ['R5_REQUEST']),
                    job_id=int(os.environ['R5_JOB']), attempt=1)
        finally:
            engine.dispose()
        if os.environ['R5_FAILURE'] == 'transient':
            raise IngestionStageError('provider', retryable=True)
        return super().embed_document(*args)


if __name__ == '__main__':
    from training_lineage import database_url
    from training_worker.isolation import run_bounded
    base = Path('governanca/mudancas/2026-11-30-apps-worker-upload/evidencias/T-028')
    settings = WorkerSettings(database_url=database_url(), memory_bytes=64*1024**3, address_space_bytes=64*1024**3)
    profiles = [run_bounded('__main__:profile_parse', (str((FIXTURES/f'study.{suffix}').resolve()),), settings)
                for suffix in ('pdf','docx')]
    (base/'calibracao-memoria-r5.json').write_text(json.dumps({'profiling_AS_bytes':settings.address_space_bytes,
        'model_calls':0,'profiles':profiles},indent=2)+'\n')
    print(json.dumps(profiles))


class UnavailableModelConnection(ExternalModels):
    def __init__(self, settings):
        raise ConnectionError('private-before-ingestion')


def test_R5_failure_before_protocol_requests_retry_not_internal(database, product, monkeypatch):
    import training_ingestion.indexing as indexing
    from training_worker.jobs import IngestaoTransitoria
    monkeypatch.setattr(indexing, 'GeminiModels', UnavailableModelConnection)
    request, job = create_request(database)
    with pytest.raises(IngestaoTransitoria):
        execute(product, request, job)
    row = request_row(database, request)
    assert row['state']=='processando' and row['reason'] is None
    assert content_exists(database, request)
