"""T-037: regressões dos nits da T-029; casos antes da implementação."""
import asyncio
import tracemalloc
from uuid import uuid4


def test_uuid_malformado_mesmo_404(api, alice):
    session = api.login('alice@example.com')
    absent = api.request('GET', f'/documents/{uuid4()}', session=session)
    malformed = api.request('GET', '/documents/isto-nao-e-uuid', session=session)
    assert malformed.status_code == absent.status_code == 404
    assert malformed.json() == absent.json() == {'detail': 'Not Found'}
    assert malformed.headers['cache-control'] == 'no-store'


def test_upload_503_publicado_no_openapi(app):
    response = app.openapi()['paths']['/documents']['post']['responses']['503']
    assert 'application/json' in response['content']
    assert 'Retry-After' in response['headers']


def test_leitura_20_mib_sem_segunda_copia():
    from training_api.document_routes import read_upload_body
    size = 20 * 1024 * 1024
    chunk = b'a' * (64 * 1024)

    class Request:
        async def stream(self):
            for _ in range(size // len(chunk)):
                yield chunk

    tracemalloc.start()
    try:
        data = asyncio.run(read_upload_body(Request(), size))
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert isinstance(data, bytes) and len(data) == size
    assert peak < size * 1.6, peak


def test_no_store_com_root_path(api, alice, app):
    app.root_path = '/api'
    session = api.login('alice@example.com')
    response = api.request('GET', '/api/documents', session=session)
    assert response.status_code == 200
    assert response.headers['cache-control'] == 'no-store'
