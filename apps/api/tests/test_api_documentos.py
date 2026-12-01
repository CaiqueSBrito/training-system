"""T-029 / fase 1 G3: casos propostos, sem implementar as rotas.

Postgres descartável da fixture canônica; sessão/CSRF, contratos, fila e
persistência reais. Nenhum worker roda. Só arquivos novos nesta fase.
"""
import asyncio
import secrets

import httpx
from dataclasses import replace
from hashlib import sha256
from uuid import uuid4

import pytest
from sqlalchemy import select, text
from training_contracts.documentos import DocumentoPedido, ListaDocumentos, RecusaEnvio
from training_lineage import tables as t
from training_lineage.fila import FILA_INGESTAO, TAREFA_INGESTAO

from api_auth_support import Api, BASE_URL, SESSION_COOKIE, CSRF_HEADER
from api_documentos_support import MAX_BYTES, MARKDOWN, counts, docx, raw_upload, seed, upload


@pytest.fixture(autouse=True)
def document_attempt_secret(monkeypatch):
    monkeypatch.setenv('API_ATTEMPT_KEY_SECRET', secrets.token_hex(32))


@pytest.fixture
def sender(api, alice):
    return api.login('alice@example.com')


def refusal(response, status, reason):
    assert response.status_code == status, response.text
    assert RecusaEnvio.model_validate(response.json()).motivo.value == reason
    assert response.headers['cache-control'] == 'no-store'


@pytest.mark.parametrize('name,data,format', [
    ('../aula ç.md', MARKDOWN, 'markdown'),
    ('aula.MARKDOWN', MARKDOWN, 'markdown'),
    ('aula.pdf', b'%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF\n', 'pdf'),
    ('aula.docx', docx(), 'docx'),
])
def test_doc_env_001_accepts_content_and_commits_request_bytes_job(api, sender, alice, bob, database, name, data, format):
    response = upload(api, sender, data, name, params={'owner_id': bob['id']},
                      headers={'Content-Type': 'application/x-untrusted', 'X-Owner-Id': str(bob['id'])})
    assert response.status_code == 202, response.text
    result = DocumentoPedido.model_validate(response.json())
    assert result.estado.value == 'pendente' and result.formato.value == format
    assert result.nome_arquivo == name.rsplit('/', 1)[-1]
    assert result.tamanho_bytes == len(data) and result.motivo is None
    assert result.document_version_id is None
    assert response.headers['cache-control'] == 'no-store'
    with database.connect() as connection:
        row = connection.execute(select(t.document_request)).mappings().one()
        assert row['request_id'] == result.pedido_id and row['owner_id'] == str(alice['id'])
        assert row['sha256'] == sha256(data).hexdigest()
        assert row['state'] == 'pendente' and row['filename'] == result.nome_arquivo
        assert bytes(connection.scalar(select(t.document_request_content.c.content))) == data
        job = connection.execute(text('SELECT * FROM procrastinate_jobs')).mappings().one()
        assert job['id'] == row['job_id'] and job['status'] == 'todo'
        assert job['task_name'] == TAREFA_INGESTAO and job['queue_name'] == FILA_INGESTAO
        assert job['args'] == {'request_id': str(result.pedido_id)}
        assert job['lock'] == job['queueing_lock'] == f'document_request:{result.pedido_id}'
    assert counts(database) == (1, 1, 1)


@pytest.mark.parametrize('method,path', [('POST', '/documents'), ('GET', '/documents'),
                                       ('GET', '/documents/' + str(uuid4()))])
@pytest.mark.parametrize('cookie', [None, 'invalid-session'])
def test_doc_env_001_doc_est_001_requires_session(api, database, method, path, cookie):
    response = api.request(method, path, cookie=cookie, content=MARKDOWN)
    assert response.status_code == 401, response.text
    assert counts(database) == (0, 0, 0)


@pytest.mark.parametrize('csrf', ['missing', 'invalid', 'other-session'])
def test_doc_env_001_csrf_without_effect(api, sender, database, csrf):
    value = None if csrf == 'missing' else 'invalid'
    if csrf == 'other-session':
        value = api.login('alice@example.com').csrf
    response = api.request('POST', '/documents', session=sender, csrf=value,
                           headers={'X-File-Name': 'a.md'}, content=MARKDOWN)
    assert response.status_code == 403, response.text
    assert counts(database) == (0, 0, 0)


def test_doc_env_001_queue_insert_failure_rolls_back(api, sender, database):
    # Falha real de INSERT na fila, no PG exclusivo, sem patch de persistência.
    with database.begin() as connection:
        connection.execute(text("ALTER TABLE procrastinate_jobs ADD CONSTRAINT t029_reject_enqueue "
                                "CHECK (task_name <> 'training.documentos.ingerir_pedido')"))
    async def send():
        transport = httpx.ASGITransport(app=api._app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
            return await client.post('/documents', content=MARKDOWN, headers={
                'Cookie': f'{SESSION_COOKIE}={sender.token}', CSRF_HEADER: sender.csrf, 'X-File-Name': 'a.md'})
    response = api.client().portal.call(send)
    assert response.status_code in (500, 503), response.text
    assert counts(database) == (0, 0, 0)


@pytest.mark.parametrize('chunked', [False, True])
def test_doc_env_002_limit_before_reading_tail(app, api, sender, database, chunked):
    chunks = [b'x' * 65536] * (MAX_BYTES // 65536) + [b'x', b'NEVER_READ']
    status, body, headers, received = raw_upload(app, api, sender, chunks,
                                               length=None if chunked else MAX_BYTES + 1)
    assert status == 413, body
    assert RecusaEnvio.model_validate(body).motivo.value == 'tamanho_excedido'
    assert headers[b'cache-control'] == b'no-store'
    assert received == ([65536] * (MAX_BYTES // 65536) + [1] if chunked else [])
    assert sum(received) <= MAX_BYTES + 1
    assert counts(database) == (0, 0, 0)


def test_doc_env_002_exact_limit_is_accepted(api, sender, database):
    response = upload(api, sender, b'x' * MAX_BYTES)
    assert response.status_code == 202, response.text
    assert DocumentoPedido.model_validate(response.json()).tamanho_bytes == MAX_BYTES
    assert counts(database) == (1, 1, 1)


@pytest.mark.parametrize('cookie,csrf,status', [(False, False, 401), (True, False, 403)])
def test_doc_env_001_auth_precedes_body(app, api, sender, database, cookie, csrf, status):
    actual, _, _, received = raw_upload(app, api, sender, [b'NEVER_READ'],
                                       length=MAX_BYTES + 1, cookie=cookie, csrf=csrf)
    assert actual == status
    assert received == [] and counts(database) == (0, 0, 0)


@pytest.mark.parametrize('name,data,reason', [
    ('evil.pdf', b'MZ\x00\x01executable', 'formato_nao_suportado'),
    ('fake.pdf', MARKDOWN, 'formato_nao_suportado'),
    ('fake.md', b'%PDF-1.4\n%%EOF', 'formato_nao_suportado'),
    ('empty.md', b'', 'arquivo_vazio'),
    ('bad.md', b'\xff\x00', 'formato_nao_suportado'),
    ('bomb.docx', docx(bomb=True), 'pacote_excede_limites'),
])
def test_doc_env_003_rejects_content_without_writes(api, sender, database, name, data, reason):
    refusal(upload(api, sender, data, name), 415, reason)
    assert counts(database) == (0, 0, 0)


@pytest.mark.parametrize('name', [None, '%ZZ.md', '%FF.md', '%', '%2E%2E%2F'])
def test_doc_env_001_invalid_filename(api, sender, database, name):
    response = api.request('POST', '/documents', session=sender, csrf=sender.csrf, content=MARKDOWN,
                           headers={} if name is None else {'X-File-Name': name})
    refusal(response, 400, 'nome_arquivo_invalido')
    assert counts(database) == (0, 0, 0)


def test_doc_lim_001_tenth_allowed_eleventh_rejected(api, sender, alice, database):
    for _ in range(9):
        seed(database, str(alice['id']), 'falhou', 'erro_interno')
    assert upload(api, sender).status_code == 202
    before = counts(database)
    refusal(upload(api, sender), 429, 'limite_de_envios')
    assert counts(database) == before


@pytest.mark.parametrize('states', [('pendente', 'pendente'), ('pendente', 'processando'),
                                  ('processando', 'processando')])
def test_doc_lim_001_two_active_block_third(api, sender, alice, database, states):
    for state in states:
        seed(database, str(alice['id']), state)
    before = counts(database)
    refusal(upload(api, sender), 429, 'ingestoes_simultaneas')
    assert counts(database) == before


def test_doc_lim_001_window_and_owner_isolation(api, sender, alice, bob, database):
    for _ in range(10):
        seed(database, str(alice['id']), 'falhou', 'erro_interno', age_seconds=3601)
        seed(database, str(bob['id']), 'falhou', 'erro_interno')
    seed(database, str(bob['id']))
    seed(database, str(bob['id']), 'processando')
    assert upload(api, sender).status_code == 202
    assert counts(database) == (23, 3, 23)


def test_doc_lim_001_concurrent_same_owner_serialized(api, sender, alice, database):
    seed(database, str(alice['id']))
    # Duas requisições simultâneas no loop da aplicação já iniciada.
    async def send():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api._app), base_url=BASE_URL) as client:
            async def one():
                return await client.post('/documents', content=MARKDOWN, headers={
                    'Cookie': f'{SESSION_COOKIE}={sender.token}', CSRF_HEADER: sender.csrf, 'X-File-Name': 'a.md'})
            return await asyncio.gather(one(), one())
    responses = api.client().portal.call(send)
    assert sorted(r.status_code for r in responses) == [202, 429]
    refusal(next(r for r in responses if r.status_code == 429), 429, 'ingestoes_simultaneas')
    assert counts(database) == (2, 2, 2)


@pytest.mark.parametrize('state,reason', [('pendente', None), ('processando', None), ('pronto', None),
    ('recusado', 'injecao_detectada'), ('recusado', 'formato_nao_suportado'),
    ('recusado', 'pacote_excede_limites'), ('falhou', 'erro_interno'),
    ('falhou', 'indisponibilidade_temporaria')])
def test_doc_est_001_get_states_categorical_and_private(api, sender, alice, database, state, reason):
    request_id = seed(database, str(alice['id']), state, reason)
    response = api.request('GET', f'/documents/{request_id}', session=sender)
    assert response.status_code == 200, response.text
    result = DocumentoPedido.model_validate(response.json())
    assert result.pedido_id == request_id and result.estado.value == state
    assert (result.motivo.value if result.motivo else None) == reason
    assert result.nome_arquivo == 'biologia.md' and result.tamanho_bytes == len(MARKDOWN)
    assert response.headers['cache-control'] == 'no-store'
    assert MARKDOWN.decode() not in response.text and 'Traceback' not in response.text
    assert not {'content', 'owner_id', 'sha256', 'job_id', 'reason'} & response.json().keys()


def test_doc_est_001_list_only_owner_ordered(api, sender, alice, bob, database):
    first = seed(database, str(alice['id']), 'falhou', 'erro_interno')
    second = seed(database, str(alice['id']))
    seed(database, str(bob['id']))
    response = api.request('GET', '/documents', session=sender, params={'owner_id': bob['id']})
    assert response.status_code == 200, response.text
    result = ListaDocumentos.model_validate(response.json())
    assert [d.pedido_id for d in result.documentos] == [second, first]
    assert response.headers['cache-control'] == 'no-store'


def test_doc_est_001_other_owner_and_missing_same_404(api, sender, bob, database):
    foreign = seed(database, str(bob['id']))
    responses = [api.request('GET', f'/documents/{key}', session=sender) for key in (foreign, uuid4())]
    assert [r.status_code for r in responses] == [404, 404]
    assert responses[0].content == responses[1].content
    assert all(r.headers.get('cache-control') == 'no-store' for r in responses)


def test_doc_est_001_empty_list(api, sender):
    response = api.request('GET', '/documents', session=sender)
    assert response.status_code == 200, response.text
    assert ListaDocumentos.model_validate(response.json()).documentos == []


def test_doc_env_002_doc_lim_001_configurable(app, api, sender, database):
    # Primeiro exige a interface HTTP: fase vermelha deve indicar rota ausente.
    response = api.request('GET', '/documents', session=sender)
    assert response.status_code == 200, response.text
    from training_api.app import create_app
    settings = replace(app.state.settings, documents_max_bytes=32,
                       documents_max_per_window=1, documents_window_seconds=60,
                       documents_max_active_per_owner=1)
    other = Api(create_app(settings))
    try:
        refusal(upload(other, sender, b'x' * 33), 413, 'tamanho_excedido')
        assert upload(other, sender, b'x' * 32).status_code == 202
        refusal(upload(other, sender, b'x'), 429, 'limite_de_envios')
        assert counts(database) == (1, 1, 1)
    finally:
        other.close()


def test_doc_lim_001_precheck_does_not_read_body(app, api, sender, alice, database):
    seed(database, str(alice['id']))
    seed(database, str(alice['id']), 'processando')
    status, body, _, received = raw_upload(app, api, sender, [b'NEVER_READ'])
    assert status == 429, body
    assert RecusaEnvio.model_validate(body).motivo.value == 'ingestoes_simultaneas'
    assert received == [] and counts(database) == (2, 2, 2)


def test_doc_est_001_list_maximum_100(api, sender, alice, database):
    ids = [seed(database, str(alice['id']), 'falhou', 'erro_interno') for _ in range(101)]
    response = api.request('GET', '/documents', session=sender)
    assert response.status_code == 200, response.text
    result = ListaDocumentos.model_validate(response.json())
    assert [d.pedido_id for d in result.documentos] == list(reversed(ids[1:]))
    assert response.headers['cache-control'] == 'no-store'


def test_doc_env_001_doc_est_001_openapi_contracts(app):
    paths = app.openapi()['paths']
    assert '/documents' in paths, 'Rotas /documents ausentes'
    schemas = [('post', '/documents', '202', 'DocumentoPedido'),
               ('get', '/documents', '200', 'ListaDocumentos'),
               ('get', '/documents/{pedido_id}', '200', 'DocumentoPedido')]
    # O nome local do parâmetro não muda a interface HTTP.
    detail = next(path for path in paths if path.startswith('/documents/{'))
    schemas[-1] = ('get', detail, '200', 'DocumentoPedido')
    for method, path, status, model in schemas:
        schema = paths[path][method]['responses'][status]['content']['application/json']['schema']
        assert schema == {'$ref': f'#/components/schemas/{model}'}
    for status in ('400', '413', '415', '429'):
        schema = paths['/documents']['post']['responses'][status]['content']['application/json']['schema']
        assert schema == {'$ref': '#/components/schemas/RecusaEnvio'}
