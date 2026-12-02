"""R7: orçamento integral com filho spawn real; somente modelos são dublês."""
import os
from pathlib import Path
import resource
import time

import pytest
from training_contracts.documentos import FormatoDocumento
from training_worker.config import WorkerSettings
from training_worker.isolation import run_bounded
from training_worker.jobs import classificar_falha, IngestaoTransitoria, TentativasIngestao

from test_worker_documentos import (
    ExternalModels, product, create_request, execute, assert_terminal,
    request_row, content_exists, context,
)


def probe(kind, filename):
    """Executado no processo filho real, sob os limites do supervisor."""
    if kind == 'wall':
        time.sleep(60)
    elif kind == 'memory':
        bytearray(256*1024**2)
    elif kind == 'cpu':
        while True:
            pass
    elif kind == 'file':
        with open(filename, 'wb') as stream:
            stream.write(b'x'*1024)
    elif kind == 'death':
        os._exit(70)
    elif kind == 'empty':
        os._exit(0)
    elif kind == 'ipc':
        return {object()}
    elif kind == 'parse':
        from training_ingestion import IngestionError
        raise IngestionError('falha_no_parse: private-document-detail')
    elif kind == 'limits':
        return {name: resource.getrlimit(getattr(resource, name)) for name in
                ('RLIMIT_DATA', 'RLIMIT_AS', 'RLIMIT_CPU', 'RLIMIT_FSIZE')}
    return {'ok': True}


@pytest.mark.parametrize('kind', ['wall', 'memory', 'cpu', 'file', 'death', 'empty', 'ipc', 'parse'])
def test_R7_real_child_distinguishes_budget_from_content(tmp_path, kind):
    settings = WorkerSettings(database_url='unused', wall_seconds=5 if kind == 'wall' else 30,
        memory_bytes=64*1024**2 if kind == 'memory' else 4*1024**3,
        cpu_seconds=1 if kind == 'cpu' else (4 if kind == 'wall' else 29),
        file_bytes=128 if kind == 'file' else 20*1024**2)
    with pytest.raises(Exception) as raised:
        run_bounded('test_worker_r7_semantica_limites:probe', (kind, str(tmp_path/'large')), settings)
    decision = classificar_falha(raised.value)
    expected = ('timeout', True, None, None) if kind == 'wall' else (
        ('parse', False, 'recusado', 'arquivo_invalido') if kind == 'parse'
        else ('internal', False, 'falhou', 'erro_interno'))
    assert (decision.category, decision.retryable, decision.state, decision.reason) == expected
    assert 'private-document-detail' not in str(raised.value)
    assert raised.value.__cause__ is None


def test_R7_child_keeps_all_resource_limits(tmp_path):
    settings = WorkerSettings(database_url='unused')
    actual = run_bounded('test_worker_r7_semantica_limites:probe', ('limits', str(tmp_path/'unused')), settings)
    assert actual == {
        'RLIMIT_DATA': [settings.memory_bytes]*2,
        'RLIMIT_AS': [settings.address_space_bytes]*2,
        'RLIMIT_CPU': [settings.cpu_seconds]*2,
        'RLIMIT_FSIZE': [settings.file_bytes]*2,
    }


class BudgetModels(ExternalModels):
    def embed_document(self, *args):
        # A marca prova que o prazo atingiu etapa posterior ao parse real.
        Path(os.environ['R7_MARKER']).touch()
        kind = os.environ['R7_FAILURE']
        if kind == 'memory':
            raise MemoryError('private-document-detail')
        probe(kind, os.environ['R7_OUTPUT'])
        return super().embed_document(*args)


def budget_app(database, product, monkeypatch, tmp_path, kind):
    import training_ingestion.indexing as indexing
    from training_worker.app import create_worker_app
    monkeypatch.setattr(indexing, 'GeminiModels', BudgetModels)
    monkeypatch.setenv('R7_FAILURE', kind)
    monkeypatch.setenv('R7_MARKER', str(tmp_path/'reached-model'))
    monkeypatch.setenv('R7_OUTPUT', str(tmp_path/'large'))
    settings = WorkerSettings(database_url=database.url, env_file='/nonexistent-t028.env',
        tmpdir=str(tmp_path/'worker'), wall_seconds=12 if kind == 'wall' else 60,
        cpu_seconds=1 if kind == 'cpu' else (11 if kind == 'wall' else 59),
        file_bytes=128 if kind == 'file' else 20*1024**2)
    return create_worker_app(settings, engine=database)


def test_R7_post_parse_deadline_retries_only_until_eighth_attempt(database, product, monkeypatch, tmp_path, caplog):
    app = budget_app(database, product, monkeypatch, tmp_path, 'wall')
    request, job = create_request(database)
    # Cada execução atravessa o supervisor e o processo filho reais. A reserva
    # deixada pelo kill não é removida à força: próximas tentativas podem Busy.
    for attempt in range(7):
        with pytest.raises(IngestaoTransitoria) as raised:
            execute(app, request, job, attempt)
        if attempt == 0:
            assert raised.value.categoria == 'timeout'
            assert (tmp_path/'reached-model').exists()
        row = request_row(database, request)
        assert row['state'] == 'processando' and row['reason'] is None
        assert row['attempt'] == attempt and content_exists(database, request)
        assert TentativasIngestao().get_retry_decision(
            exception=raised.value, job=context(app, job, attempt).job) is not None
    execute(app, request, job, 7)
    assert_terminal(database, request, 'falhou', 'indisponibilidade_temporaria')
    assert TentativasIngestao().get_retry_decision(
        exception=IngestaoTransitoria('timeout'), job=context(app, job, 7).job) is None
    # Reexecução do pedido encerrado não ressuscita nem inicia outro filho.
    execute(app, request, job, 8)
    assert_terminal(database, request, 'falhou', 'indisponibilidade_temporaria')
    assert 'private-document-detail' not in caplog.text


@pytest.mark.parametrize('kind', ['memory', 'cpu', 'file', 'death'])
def test_R7_resource_or_undetermined_death_finishes_without_retry(database, product, monkeypatch, tmp_path, kind, caplog):
    app = budget_app(database, product, monkeypatch, tmp_path, kind)
    request, job = create_request(database)
    execute(app, request, job)
    assert_terminal(database, request, 'falhou', 'erro_interno')
    assert 'categoria=internal' in caplog.text
    assert 'private-document-detail' not in caplog.text


def test_R7_corrupt_pdf_keeps_specific_content_refusal(database, product):
    # Assinatura aceita pela validação, estrutura PDF comprovadamente inválida
    # para o parser real; nenhum serviço de modelo deve ser chamado.
    data = b'%PDF-1.7\nnot-a-pdf-object\n%%EOF'
    request, job = create_request(database, data=data, filename='corrompido.pdf', format=FormatoDocumento.PDF)
    execute(product, request, job)
    assert_terminal(database, request, 'recusado', 'arquivo_invalido', data=data)
