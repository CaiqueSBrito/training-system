"""R8: configuração preserva CPU < prazo integral < lease da ingestão."""
import pytest
from sqlalchemy import URL

from training_ingestion.protocol import LEASE_SECONDS
from training_worker.config import WorkerSettings

DATABASE = URL.create('postgresql+psycopg', host='localhost', database='unused')


def test_R8_defaults_keep_order_required_by_alternative_a():
    settings = WorkerSettings(database_url=DATABASE)
    assert settings.cpu_seconds == 300
    assert settings.wall_seconds == 600
    assert settings.cpu_seconds < settings.wall_seconds < LEASE_SECONDS


@pytest.mark.parametrize('cpu,wall', [(1, 2), (LEASE_SECONDS-2, LEASE_SECONDS-1)])
def test_R8_strictly_ordered_boundaries_are_valid(cpu, wall):
    settings = WorkerSettings(database_url=DATABASE, cpu_seconds=cpu, wall_seconds=wall)
    assert settings.cpu_seconds == cpu and settings.wall_seconds == wall


@pytest.mark.parametrize('cpu,wall', [(300, 300), (301, 300)])
def test_R8_constructor_rejects_cpu_equal_or_above_wall(cpu, wall):
    with pytest.raises(ValueError, match='WORKER_CPU_SECONDS.*menor.*WORKER_WALL_SECONDS'):
        WorkerSettings(database_url=DATABASE, cpu_seconds=cpu, wall_seconds=wall)


@pytest.mark.parametrize('wall', [LEASE_SECONDS, LEASE_SECONDS+1])
def test_R8_constructor_rejects_wall_equal_or_above_lease(wall):
    with pytest.raises(ValueError, match=f'WORKER_WALL_SECONDS.*menor.*lease.*{LEASE_SECONDS}'):
        WorkerSettings(database_url=DATABASE, cpu_seconds=300, wall_seconds=wall)


@pytest.fixture
def clean_worker_environment(monkeypatch):
    import os
    for name in tuple(os.environ):
        if name.startswith('WORKER_'):
            monkeypatch.delenv(name)
    # Pré-condição de leitura de configuração, sem conexão com banco.
    for name in ('APP_POSTGRES_DB', 'APP_POSTGRES_USER', 'APP_POSTGRES_PASSWORD'):
        monkeypatch.setenv(name, 'r8-local-config-only')


@pytest.mark.parametrize('values,message', [
    ({'WORKER_CPU_SECONDS': '600'}, 'WORKER_CPU_SECONDS.*WORKER_WALL_SECONDS'),
    ({'WORKER_WALL_SECONDS': str(LEASE_SECONDS)}, 'WORKER_WALL_SECONDS.*lease'),
])
def test_R8_environment_cannot_bypass_order(clean_worker_environment, monkeypatch, tmp_path, values, message):
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=message):
        WorkerSettings.from_env(tmp_path/'missing.env')


@pytest.mark.parametrize('cpu,wall,message', [
    (20, 20, 'WORKER_CPU_SECONDS.*WORKER_WALL_SECONDS'),
    (20, LEASE_SECONDS, 'WORKER_WALL_SECONDS.*lease'),
])
def test_R8_env_file_cannot_bypass_order(clean_worker_environment, tmp_path, cpu, wall, message):
    path = tmp_path/'worker.env'
    path.write_text(f'WORKER_CPU_SECONDS={cpu}\nWORKER_WALL_SECONDS={wall}\n')
    with pytest.raises(ValueError, match=message):
        WorkerSettings.from_env(path)


def test_R8_valid_env_overrides_valid_file(clean_worker_environment, monkeypatch, tmp_path):
    path = tmp_path/'worker.env'
    path.write_text('WORKER_CPU_SECONDS=10\nWORKER_WALL_SECONDS=20\n')
    monkeypatch.setenv('WORKER_CPU_SECONDS', '11')
    settings = WorkerSettings.from_env(path)
    assert settings.cpu_seconds == 11 and settings.wall_seconds == 20
