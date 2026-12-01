"""T-028/G3: somente recursos descartáveis; nunca usa coleções compartilhadas."""
import subprocess
import time
from urllib.request import urlopen
from uuid import uuid4

import pytest
from qdrant_client import QdrantClient
from sqlalchemy import create_engine, text
from training_lineage import create_lineage_engine, migrate


@pytest.fixture
def database():
    admin = create_lineage_engine()
    name = 'test_worker_' + uuid4().hex
    with admin.connect().execution_options(isolation_level='AUTOCOMMIT') as conn:
        conn.execute(text(f'CREATE DATABASE "{name}" TEMPLATE template0'))
    engine = create_engine(admin.url.set(database=name), hide_parameters=True)
    try:
        migrate(engine, 'head')
        yield engine
    finally:
        engine.dispose()
        with admin.connect().execution_options(isolation_level='AUTOCOMMIT') as conn:
            conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture(scope='session')
def qdrant_url():
    name = 'test-t028-qdrant-' + uuid4().hex
    subprocess.run(['docker', 'run', '--pull=never', '--rm', '-d', '--name', name,
                    '-p', '127.0.0.1::6333', '-e', 'QDRANT__TELEMETRY_DISABLED=true',
                    'qdrant/qdrant:v1.20.2'], check=True, capture_output=True)
    try:
        address = subprocess.check_output(['docker', 'port', name, '6333/tcp'], text=True).strip()
        url = 'http://' + address
        deadline = time.monotonic() + 30
        while True:
            try:
                with urlopen(url + '/readyz', timeout=1) as response:
                    assert response.status == 200
                break
            except (OSError, AssertionError):
                if time.monotonic() >= deadline:
                    raise RuntimeError('Bloqueado: Qdrant descartável indisponível') from None
                time.sleep(.2)
        yield url
    finally:
        subprocess.run(['docker', 'rm', '-f', name], check=True, capture_output=True)


@pytest.fixture
def isolated_index(qdrant_url):
    client = QdrantClient(url=qdrant_url, cloud_inference=True)
    collection = 'gemini-embedding-2@3072@fmt-v1'
    # Servidor exclusivo desta sessão. Cada caso começa sem coleção.
    if client.collection_exists(collection):
        client.delete_collection(collection)
    try:
        yield client, collection
    finally:
        if client.collection_exists(collection):
            client.delete_collection(collection)
        client.close()
