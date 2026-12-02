"""T-028 R4: casos novos escritos antes das correções, sem APIs reais."""
import asyncio
from dataclasses import replace
import errno
import os
from pathlib import Path
import time

import pytest
from sqlalchemy import text
from training_contracts.documentos import EstadoPedido, MotivoPedido
from training_lineage.documentos import DocumentRequestRepository
from training_lineage.fila import TAREFA_RECONCILIACAO
from training_worker.config import WorkerSettings

from test_worker_documentos import ExternalModels, product, create_request, execute, assert_terminal, CONTENT


class SlowModels(ExternalModels):
    def embed_document(self, *args):
        time.sleep(30)
        return super().embed_document(*args)


class MemoryModels(ExternalModels):
    def embed_document(self, *args):
        raise MemoryError()


def test_R4_fixed_filename_accepts_long_multibyte_name(database, isolated_index, product):
    request, job = create_request(database, filename='ç'*200+'.md')
    execute(product, request, job)
    assert_terminal(database, request, 'pronto')


def test_R4_worker_and_public_ingestion_are_equivalent(database, isolated_index, product, tmp_path):
    from training_ingestion import ingest_document
    request, job = create_request(database)
    execute(product, request, job)
    worker = assert_terminal(database, request, 'pronto')
    path = tmp_path/'documento.md'
    path.write_bytes(CONTENT)
    direct = ingest_document(path, 'direct-owner', engine=database, env_file='/nonexistent-t028.env')
    with database.connect() as conn:
        def signature(version):
            return [(r.text, r.allowed, r.revision) for r in conn.execute(text('''SELECT c.text,d.allowed,d.revision
                FROM chunk c JOIN effective_chunk_decision d USING(chunk_id)
                WHERE c.document_version_id=:v ORDER BY c.start_offset'''), {'v': version})]
        assert signature(worker['document_version_id']) == signature(direct.version.document_version_id)
        assert conn.scalar(text("SELECT count(*) FROM ingestion_reservation WHERE phase='ready'")) == 2
        assert conn.scalar(text('SELECT count(*) FROM index_ack')) == 2


def test_R4_attempt_fencing_and_content_repr(database, product):
    request, job = create_request(database)
    with database.begin() as conn:
        repo = DocumentRequestRepository(conn)
        old = repo.claim(request, job_id=job, attempt=0)
        assert CONTENT.decode() not in repr(old)
        assert 'content=' not in repr(old)
    with database.begin() as conn:
        repo = DocumentRequestRepository(conn)
        assert repo.claim(request, job_id=job, attempt=1)
        assert not repo.touch(request, job_id=job, attempt=0)
        assert not repo.finish(request, job_id=job, attempt=0, state=EstadoPedido.FALHOU,
                               reason=MotivoPedido.ERRO_INTERNO, document_version_id=None)
        assert repo.touch(request, job_id=job, attempt=1)
        assert repo.finish(request, job_id=job, attempt=1, state=EstadoPedido.FALHOU,
                           reason=MotivoPedido.ERRO_INTERNO, document_version_id=None)
    assert_terminal(database, request, 'falhou', 'erro_interno')


@pytest.mark.parametrize('kind', ['wall', 'memory', 'cpu', 'file'])
def test_R4_resource_limits_remain_enforced(database, isolated_index, product, tmp_path, kind):
    from training_worker.isolation import run_bounded, ResourceRejected, WallTimeExceeded
    settings = WorkerSettings(database_url=database.url, tmpdir=str(tmp_path/'worker'),
        wall_seconds=25 if kind == 'wall' else 10,
        memory_bytes=64*1024*1024 if kind == 'memory' else 4*1024**3,
        cpu_seconds=1 if kind == 'cpu' else (20 if kind == 'wall' else 9),
        file_bytes=128 if kind == 'file' else 20*1024**2)
    with pytest.raises(WallTimeExceeded if kind == 'wall' else ResourceRejected):
        run_bounded('test_worker_security_r4:resource_probe', (kind, str(tmp_path/'large')), settings)


def resource_probe(kind, filename):
    if kind == 'wall':
        time.sleep(30)
    elif kind == 'memory':
        bytearray(256*1024**2)
    elif kind == 'cpu':
        while True:
            pass
    elif kind == 'file':
        with open(filename, 'wb') as stream:
            stream.write(b'x'*1024)
    return {'ok': True}


def test_R4_memory_failure_of_model_is_internal(database, product, isolated_index, monkeypatch):
    import training_ingestion.indexing as indexing
    from training_worker.app import create_worker_app
    monkeypatch.setattr(indexing, 'GeminiModels', MemoryModels)
    app = create_worker_app(WorkerSettings(database_url=database.url, env_file='/nonexistent-t028.env'), engine=database)
    request, job = create_request(database)
    execute(app, request, job)
    assert_terminal(database, request, 'falhou', 'erro_interno')


def test_R4_tmpdir_private_stale_removed_active_preserved(tmp_path):
    from training_worker.temporary import prepare_tmpdir, private_job_directory
    root = tmp_path/'worker'
    prepare_tmpdir(root)
    assert root.stat().st_mode & 0o777 == 0o700
    stale = root/'stale'
    stale.mkdir();(stale/'documento.md').write_bytes(b'secret')
    with private_job_directory(root) as active:
        (active/'documento.md').write_bytes(b'active')
        prepare_tmpdir(root)
        assert not stale.exists()
        assert (active/'documento.md').exists()
    assert not active.exists()


@pytest.mark.parametrize('pending', [False, True])
def test_R4_reconciliation_recovered_at_startup_without_execution_lock(database, product, pending):
    from training_worker.reconciliation import recover_stalled_reconciliation
    task = product.tasks[TAREFA_RECONCILIACAO]
    assert task.lock is None
    with database.begin() as conn:
        worker = conn.scalar(text("INSERT INTO procrastinate_workers(last_heartbeat) VALUES (now()-interval '5 minutes') RETURNING id"))
        job = conn.scalar(text("""INSERT INTO procrastinate_jobs(task_name,queue_name,args,status,worker_id,lock,queueing_lock)
            VALUES (CAST(:name AS TEXT),'documentos',json_build_object('timestamp',0),'doing',:worker,CAST(:name AS TEXT),CAST(:name AS TEXT)) RETURNING id"""), {'name': TAREFA_RECONCILIACAO, 'worker': worker})
    expected_job = job
    if pending:
        with database.begin() as conn:
            expected_job = conn.scalar(text("""INSERT INTO procrastinate_jobs(task_name,queue_name,args,queueing_lock)
                VALUES (CAST(:name AS TEXT),'documentos',json_build_object('timestamp',0),CAST(:name AS TEXT)) RETURNING id"""), {'name': TAREFA_RECONCILIACAO})
    async def recover():
        async with product.open_async():
            await recover_stalled_reconciliation(product)
            await recover_stalled_reconciliation(product)
            await product.run_worker_async(queues=['documentos'], concurrency=1, wait=False,
                install_signal_handlers=False, listen_notify=False, delete_jobs='never')
    asyncio.run(recover())
    with database.connect() as conn:
        assert conn.scalar(text('SELECT status FROM procrastinate_jobs WHERE id=:id'), {'id': expected_job}) == 'succeeded'
        if pending:
            assert conn.scalar(text('SELECT status FROM procrastinate_jobs WHERE id=:id'), {'id': job}) == 'failed'


@pytest.mark.parametrize('code', [errno.EIO, errno.ENOSPC, errno.EAGAIN, errno.EMFILE, errno.ENFILE])
def test_R4_only_resource_errno_is_retryable(code):
    from training_worker.jobs import classificar_falha
    assert classificar_falha(OSError(code, 'private')).retryable


@pytest.mark.parametrize('code', [errno.ENAMETOOLONG, errno.EINVAL, errno.ENOENT, errno.EISDIR])
def test_R4_deterministic_errno_is_internal(code):
    from training_worker.jobs import classificar_falha
    result = classificar_falha(OSError(code, 'private'))
    assert not result.retryable and result.reason == 'erro_interno'


def test_R4_database_detail_does_not_escape_worker_log(database, product, caplog):
    import traceback
    from training_worker.jobs import JobPersistenceFailure
    request, job = create_request(database)
    with database.begin() as conn:
        conn.execute(text("""CREATE FUNCTION test_r4_private_error() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'private-db-message' USING DETAIL='private-document-detail'; END $$"""))
        conn.execute(text('CREATE TRIGGER test_r4_private_error BEFORE UPDATE ON document_request FOR EACH ROW EXECUTE FUNCTION test_r4_private_error()'))
    with pytest.raises(JobPersistenceFailure) as failure:
        execute(product, request, job)
    rendered = ''.join(traceback.format_exception(failure.value)) + caplog.text
    assert 'private-db-message' not in rendered
    assert 'private-document-detail' not in rendered
