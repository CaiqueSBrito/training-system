"""T-028/G3: 0007/0008 aditivas, reversão protegida e invariantes reais no PG."""
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from alembic.config import Config
from alembic.script import ScriptDirectory
import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import DBAPIError
from training_lineage import create_lineage_engine, migrate
import training_lineage.migration as migration_module


@pytest.fixture
def worker_migration_database():
    admin = create_lineage_engine()
    name = 'test_t028_migration_' + uuid4().hex
    with admin.connect().execution_options(isolation_level='AUTOCOMMIT') as conn:
        conn.execute(text(f'CREATE DATABASE "{name}" TEMPLATE template0'))
    engine = create_engine(admin.url.set(database=name), hide_parameters=True)
    try:
        migrate(engine, '0006')
        yield engine
    finally:
        engine.dispose()
        with admin.connect().execution_options(isolation_level='AUTOCOMMIT') as conn:
            conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()


def snapshot(engine, tables):
    with engine.connect() as conn:
        return (conn.scalar(text('SELECT version_num FROM alembic_version')),
                sorted(inspect(conn).get_table_names()),
                {table: conn.execute(text(f'SELECT * FROM {table} ORDER BY 1')).all() for table in tables})


def add_request(engine):
    from training_lineage.fila import enqueue_ingestion
    from training_lineage.documentos import DocumentRequestRepository
    from training_contracts.documentos import FormatoDocumento
    request_id = uuid4()
    with engine.begin() as conn:
        job = enqueue_ingestion(conn, request_id)
        DocumentRequestRepository(conn).create(request_id=request_id, owner_id='owner',
            filename='material.md', format=FormatoDocumento.MARKDOWN, data=b'# Conteudo\n', job_id=job)
    return request_id, job


def test_WRK_JOB_001_linear_head_and_frozen_schema():
    from procrastinate.schema import SchemaManager
    directory = Path(migration_module.__file__).with_name('migrations')
    config = Config()
    config.set_main_option('script_location', str(directory))
    script = ScriptDirectory.from_config(config)
    assert script.get_heads() == ['0008']
    assert script.get_revision('0008').down_revision == '0007'
    assert script.get_revision('0007').down_revision == '0006'
    copied = (directory / 'sql/procrastinate-3.12.0-schema.sql').read_bytes()
    assert sha256(copied).hexdigest() == '224a8d0fcaf5ff862aa7d9149169a1733687cf90a3b2494c630ae6d7a500e98b'
    assert copied == SchemaManager.get_schema().encode()


def test_WRK_JOB_001_upgrade_downgrade_empty_preserves_0006(worker_migration_database):
    engine = worker_migration_database
    account_id = uuid4()
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO app_user(id,email,hashed_password) VALUES (:id,'keep@t028.test','$argon2id$test')"),
                     {'id': account_id})
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO document_version(document_version_id,document_id,owner_id,sha256,parser_version,created_at) VALUES ('legacy-version','legacy-doc','legacy-owner',repeat('a',64),'legacy-parser',now())"))
    old = snapshot(engine, ['app_user', 'document_version'])
    migrate(engine, '0007')
    assert {'procrastinate_jobs', 'procrastinate_workers', 'procrastinate_events', 'procrastinate_periodic_defers'} <= set(inspect(engine).get_table_names())
    migrate(engine, '0008')
    assert {'document_request', 'document_request_content'} <= set(inspect(engine).get_table_names())
    assert snapshot(engine, ['app_user', 'document_version'])[2] == old[2]
    migrate(engine, '0007')
    assert 'document_request' not in inspect(engine).get_table_names()
    migrate(engine, '0006')
    assert snapshot(engine, ['app_user', 'document_version']) == old
    with engine.connect() as conn:
        # Não deixa função/tipo/gatilho órfão no esquema após o downgrade.
        assert conn.scalar(text("SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='public' AND p.proname LIKE 'procrastinate_%'")) == 0
        assert conn.scalar(text("SELECT count(*) FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace WHERE n.nspname='public' AND t.typname LIKE 'procrastinate_%'")) == 0


@pytest.mark.parametrize('status', ['todo', 'doing'])
def test_WRK_JOB_001_downgrade_0007_refuses_active_queue(worker_migration_database, status):
    engine = worker_migration_database
    migrate(engine, '0007')
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO procrastinate_jobs(task_name,queue_name,args,status) VALUES ('test','documentos','{}',:status)"), {'status': status})
    old = snapshot(engine, ['procrastinate_jobs'])
    with pytest.raises(DBAPIError):
        migrate(engine, '0006')
    assert snapshot(engine, ['procrastinate_jobs']) == old


@pytest.mark.parametrize('terminal', [False, True])
def test_DOC_ARM_001_downgrade_0008_refuses_any_user_request(worker_migration_database, terminal):
    engine = worker_migration_database
    migrate(engine, '0008')
    request_id, job_id = add_request(engine)
    if terminal:
        from training_lineage.documentos import DocumentRequestRepository
        from training_contracts.documentos import EstadoPedido, MotivoPedido
        with engine.begin() as conn:
            repo = DocumentRequestRepository(conn)
            repo.claim(request_id, job_id=job_id)
            repo.finish(request_id, job_id=job_id, state=EstadoPedido.FALHOU,
                        reason=MotivoPedido.ERRO_INTERNO, document_version_id=None)
    tables = ['document_request', 'document_request_content', 'procrastinate_jobs']
    before = snapshot(engine, tables)
    with pytest.raises(DBAPIError):
        migrate(engine, '0007')
    assert snapshot(engine, tables) == before


@pytest.mark.parametrize('statement', [
    "DELETE FROM document_request_content",
    "UPDATE document_request_content SET content=convert_to('corrupted','UTF8')",
    "UPDATE document_request SET owner_id='different'",
    "UPDATE document_request SET sha256=repeat('b',64)",
    "UPDATE document_request SET size_bytes=99",
    "UPDATE document_request SET filename='../unsafe.md'",
    "UPDATE document_request SET requeues=4",
    "UPDATE document_request SET state='recusado',reason='erro_interno',finished_at=now()",
    "UPDATE document_request SET state='falhou',reason='erro_interno',finished_at=now()",
    "DELETE FROM document_request",
    "TRUNCATE document_request CASCADE",
])
def test_DOC_ARM_001_database_rejects_inconsistent_commit(worker_migration_database, statement):
    engine = worker_migration_database
    migrate(engine, '0008')
    add_request(engine)
    tables = ['document_request', 'document_request_content', 'procrastinate_jobs']
    before = snapshot(engine, tables)
    with pytest.raises(DBAPIError):
        with engine.begin() as conn:
            conn.execute(text(statement))
    assert snapshot(engine, tables) == before


def test_DOC_ARM_001_terminal_immutable_and_bytes_cannot_return(worker_migration_database):
    engine = worker_migration_database
    migrate(engine, '0008')
    request_id, job_id = add_request(engine)
    from training_lineage.documentos import DocumentRequestRepository
    from training_contracts.documentos import EstadoPedido, MotivoPedido
    with engine.begin() as conn:
        repo = DocumentRequestRepository(conn)
        repo.claim(request_id, job_id=job_id)
        repo.finish(request_id, job_id=job_id, state=EstadoPedido.FALHOU,
                    reason=MotivoPedido.ERRO_INTERNO, document_version_id=None)
    for sql, params in [
        ("UPDATE document_request SET state='pendente',reason=NULL,finished_at=NULL", {}),
        ("UPDATE document_request SET reason='indisponibilidade_temporaria'", {}),
        ("INSERT INTO document_request_content VALUES (:id,:data)", {'id': request_id, 'data': b'# Conteudo\n'}),
    ]:
        before = snapshot(engine, ['document_request', 'document_request_content'])
        with pytest.raises(DBAPIError):
            with engine.begin() as conn:
                conn.execute(text(sql), params)
        assert snapshot(engine, ['document_request', 'document_request_content']) == before
