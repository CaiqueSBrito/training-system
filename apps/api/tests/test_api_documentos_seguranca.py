"""T-037 ampliação A1/O2: casos escritos antes da correção de segurança."""
import asyncio
from dataclasses import replace
import json

from api_auth_support import SESSION_COOKIE
from api_documentos_support import MARKDOWN, counts, upload


async def asgi_upload(app, session, receive, filename=b'a.md'):
    sent = []
    async def send(message):
        sent.append(message)
    scope = {'type': 'http', 'asgi': {'version': '3.0', 'spec_version': '2.3'},
             'method': 'POST', 'path': '/documents', 'raw_path': b'/documents', 'root_path': '',
             'scheme': 'https', 'http_version': '1.1', 'query_string': b'',
             'headers': [(b'cookie', f'{SESSION_COOKIE}={session.token}'.encode()),
                         (b'x-csrf-token', session.csrf.encode()), (b'x-file-name', filename)],
             'client': ('203.0.113.10', 40000), 'server': ('testserver', 443)}
    await app(scope, receive, send)
    start = next(m for m in sent if m['type'] == 'http.response.start')
    body = b''.join(m.get('body', b'') for m in sent if m['type'] == 'http.response.body')
    return start['status'], json.loads(body), dict(start['headers'])


async def complete_body():
    return {'type': 'http.request', 'body': MARKDOWN, 'more_body': False}


def test_A1_quatro_envios_do_mesmo_dono_nao_bloqueiam_outro(api, alice, bob, app, database):
    one = api.login('alice@example.com')
    two = api.login('bob@example.com')

    async def exercise():
        started, release = asyncio.Event(), asyncio.Event()
        async def slow():
            started.set()
            await release.wait()
            return await complete_body()
        async def unread():
            raise AssertionError('429 deve ocorrer antes de consumir corpo/vaga global')
        pending = asyncio.create_task(asgi_upload(app, one, slow))
        try:
            await asyncio.wait_for(started.wait(), 5)
            refused = await asyncio.wait_for(asyncio.gather(
                *(asgi_upload(app, one, unread) for _ in range(3))), 5)
            assert all(r[0] == 429 and r[1] == {'motivo': 'ingestoes_simultaneas'} for r in refused)
            other = await asyncio.wait_for(asgi_upload(app, two, complete_body), 5)
            assert other[0] == 202
        finally:
            release.set()
            first = await pending
        assert first[0] == 202
    api.client().portal.call(exercise)
    assert counts(database) == (2, 2, 2)
    assert app.state.document_upload_owners == set()
    assert upload(api, one).status_code == 202  # liberação também no sucesso


def test_A1_prazo_total_408_sem_persistencia_libera_vagas(api, alice, app, database):
    session = api.login('alice@example.com')
    app.state.settings = replace(app.state.settings, documents_body_timeout_seconds=1)
    async def exercise():
        async def slow():
            await asyncio.sleep(3)
            return await complete_body()
        return await asgi_upload(app, session, slow)
    status, body, headers = api.client().portal.call(exercise)
    assert status == 408 and body == {'detail': 'Prazo de recepção do documento excedido'}
    assert headers[b'cache-control'] == b'no-store'
    assert counts(database) == (0, 0, 0)
    assert app.state.document_upload_owners == set()
    assert upload(api, session).status_code == 202


def test_O2_nome_nao_ascii_cru_400_antes_do_corpo(api, alice, app, database):
    session = api.login('alice@example.com')
    async def exercise():
        async def unread():
            raise AssertionError('Nome inválido deve ser recusado antes de ler corpo')
        return await asgi_upload(app, session, unread, filename=b'a\xe7ao.md')
    status, body, headers = api.client().portal.call(exercise)
    assert status == 400 and body == {'motivo': 'nome_arquivo_invalido'}
    assert headers[b'cache-control'] == b'no-store'
    assert counts(database) == (0, 0, 0)


def test_A1_408_publicado_no_openapi(app):
    assert 'application/json' in app.openapi()['paths']['/documents']['post']['responses']['408']['content']


def test_A1_prazo_configuravel(monkeypatch, tmp_path):
    from training_api.config import ApiSettings
    for name in ('APP_POSTGRES_DB', 'APP_POSTGRES_USER', 'APP_POSTGRES_PASSWORD'):
        monkeypatch.setenv(name, 'test')
    monkeypatch.delenv('API_DOCUMENTS_BODY_TIMEOUT_SECONDS', raising=False)
    monkeypatch.delenv('DOCUMENTS_BODY_TIMEOUT_SECONDS', raising=False)
    env = tmp_path / 'api.env'
    assert ApiSettings.from_env(env).documents_body_timeout_seconds == 60
    env.write_text('DOCUMENTS_BODY_TIMEOUT_SECONDS=12\n')
    assert ApiSettings.from_env(env).documents_body_timeout_seconds == 12
    monkeypatch.setenv('DOCUMENTS_BODY_TIMEOUT_SECONDS', '7')
    assert ApiSettings.from_env(env).documents_body_timeout_seconds == 7
    monkeypatch.setenv('API_DOCUMENTS_BODY_TIMEOUT_SECONDS', '4')
    assert ApiSettings.from_env(env).documents_body_timeout_seconds == 4
