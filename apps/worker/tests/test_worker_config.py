"""T-028/G3: configuração, registro e recusa de revisão incompatível."""
from importlib import import_module

import pytest
from sqlalchemy import text


def test_WRK_JOB_001_config_defaults_and_env(monkeypatch):
    config = import_module('training_worker.config')
    for name in ('WORKER_CONCURRENCY', 'WORKER_DOCX_MAX_ENTRADAS', 'WORKER_DOCX_MAX_TOTAL_BYTES', 'WORKER_DOCX_MAX_RAZAO'):
        monkeypatch.delenv(name, raising=False)
    settings = config.WorkerSettings.from_env()
    assert settings.concurrency == 1
    assert settings.docx_limits.max_entradas == 1000
    assert settings.docx_limits.max_total_descomprimido == 128*1024*1024
    assert settings.docx_limits.max_razao == 100
    monkeypatch.setenv('WORKER_CONCURRENCY', '2')
    monkeypatch.setenv('WORKER_DOCX_MAX_ENTRADAS', '4')
    monkeypatch.setenv('WORKER_DOCX_MAX_TOTAL_BYTES', '4096')
    monkeypatch.setenv('WORKER_DOCX_MAX_RAZAO', '8')
    settings = config.WorkerSettings.from_env()
    assert settings.concurrency == 2
    assert settings.docx_limits.max_entradas == 4
    assert settings.docx_limits.max_total_descomprimido == 4096
    assert settings.docx_limits.max_razao == 8


@pytest.mark.parametrize('key', ['WORKER_CONCURRENCY', 'WORKER_DOCX_MAX_ENTRADAS', 'WORKER_DOCX_MAX_TOTAL_BYTES', 'WORKER_DOCX_MAX_RAZAO'])
@pytest.mark.parametrize('value', ['0', '-1', 'invalid'])
def test_WRK_JOB_001_config_refuses_invalid(monkeypatch, key, value):
    config = import_module('training_worker.config')
    monkeypatch.setenv(key, value)
    with pytest.raises(ValueError):
        config.WorkerSettings.from_env()


def test_WRK_JOB_001_startup_refuses_old_revision(database):
    from training_worker.config import WorkerSettings
    from training_worker.app import create_worker_app
    # Banco descartável; downgrade vazio para simular operador que ainda não migrou.
    from training_lineage import migrate
    migrate(database, '0006')
    with pytest.raises(ValueError, match='[Mm]igra|[Rr]evis'):
        create_worker_app(WorkerSettings(database_url=database.url), engine=database)
    with database.connect() as conn:
        assert conn.scalar(text('SELECT version_num FROM alembic_version')) == '0006'
