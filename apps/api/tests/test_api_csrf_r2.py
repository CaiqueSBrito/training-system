"""T-037 R2: testes anteriores aos ajustes N1–N4 e de segredo/domínio."""
import asyncio
from dataclasses import replace
from hashlib import sha256
import hmac
import secrets

import pytest
from sqlalchemy import text

from api_documentos_support import counts, upload
from test_api_documentos_seguranca import asgi_upload


@pytest.mark.parametrize('ending', ['disconnect', 'cancel'])
def test_N1_desconexao_cancelamento_libera_dono_e_vaga(api, alice, app, database, ending):
    session = api.login('alice@example.com')
    app.state.settings = replace(app.state.settings, documents_max_uploads_in_flight=1)
    from threading import BoundedSemaphore
    app.state.document_uploads = BoundedSemaphore(1)

    async def exercise():
        started = asyncio.Event()
        received = 0
        async def receive():
            nonlocal received
            received += 1
            if received == 1:
                return {'type': 'http.request', 'body': b'# parcial', 'more_body': True}
            started.set()
            if ending == 'disconnect':
                return {'type': 'http.disconnect'}
            await asyncio.Event().wait()
        pending = asyncio.create_task(asgi_upload(app, session, receive))
        await asyncio.wait_for(started.wait(), 5)
        if ending == 'cancel':
            assert app.state.document_upload_owners == {str(alice['id'])}
            pending.cancel()
            with pytest.raises(asyncio.CancelledError):
                await pending
        else:
            status, body, headers = await pending
            assert status == 503
            assert body == {'detail': 'Não foi possível receber o documento'}
            assert headers[b'cache-control'] == b'no-store'
        assert app.state.document_upload_owners == set()
        assert app.state.document_uploads.acquire(blocking=False)
        app.state.document_uploads.release()
    api.client().portal.call(exercise)
    assert counts(database) == (0, 0, 0)
    assert upload(api, session).status_code == 202


def test_N2_uuid_publicado_preserva_404(api, alice, app):
    path = app.openapi()['paths']['/documents/{pedido_id}']['get']
    parameter = next(p for p in path['parameters'] if p['name'] == 'pedido_id')
    assert parameter['schema']['type'] == 'string'
    assert parameter['schema']['format'] == 'uuid'
    session = api.login('alice@example.com')
    assert api.request('GET', '/documents/nao-uuid', session=session).status_code == 404


@pytest.mark.parametrize('value,accepted', [('x' * 31, False), ('x' * 32, True),
                                         ('ç' * 16, True), ('ç' * 15, False)])
def test_segredo_minimo_em_bytes(value, accepted):
    from training_api.config import ApiSettings
    if accepted:
        settings = ApiSettings(database_url='postgresql+psycopg://localhost/test', csrf_secret=value)
        assert settings.csrf_secret == value
    else:
        with pytest.raises(ValueError, match='API_CSRF_SECRET'):
            ApiSettings(database_url='postgresql+psycopg://localhost/test', csrf_secret=value)


def test_segredos_iguais_recusados():
    from training_api.config import ApiSettings
    key = secrets.token_hex(32)
    with pytest.raises(ValueError, match='API_CSRF_SECRET'):
        ApiSettings(database_url='postgresql+psycopg://localhost/test', csrf_secret=key, attempt_key_secret=key)


def test_segredo_fraco_no_ambiente_recusado(monkeypatch):
    from training_api.config import ApiSettings
    monkeypatch.setenv('API_CSRF_SECRET', 'curto')
    with pytest.raises(ValueError, match='API_CSRF_SECRET'):
        ApiSettings(database_url='postgresql+psycopg://localhost/test')


def test_csrf_sem_rotulo_pre_upgrade_continua_valido(api, alice, app, database):
    session = api.login('alice@example.com')
    key = app.state.settings.csrf_secret.encode()
    old = hmac.new(key, session.token.encode(), 'sha256').hexdigest()
    new = hmac.new(key, b'csrf-v1:' + session.token.encode(), 'sha256').hexdigest()
    with database.begin() as connection:
        connection.execute(text('UPDATE auth_access_token SET csrf_token=:digest'), {'digest': sha256(old.encode()).hexdigest()})
    recovered = api.request('GET', '/auth/csrf', session=session)
    assert recovered.status_code == 200 and recovered.json()['csrf_token'] == new
    assert old != new
    for csrf in (old, new):
        # 422 pelo corpo ausente só é atingido depois de validar o CSRF.
        response = api.request('POST', '/auth/change-password', session=session, csrf=csrf)
        assert response.status_code == 422
    assert api.request('POST', '/auth/logout', session=session, csrf=old).status_code == 204


def test_N4_configuracao_canonica_prefixo_api(monkeypatch, tmp_path):
    from training_api.config import ApiSettings
    for name in ('APP_POSTGRES_DB', 'APP_POSTGRES_USER', 'APP_POSTGRES_PASSWORD'):
        monkeypatch.setenv(name, 'test')
    monkeypatch.delenv('API_DOCUMENTS_BODY_TIMEOUT_SECONDS', raising=False)
    monkeypatch.delenv('DOCUMENTS_BODY_TIMEOUT_SECONDS', raising=False)
    env = tmp_path / 'api.env'
    env.write_text('API_DOCUMENTS_BODY_TIMEOUT_SECONDS=9\nDOCUMENTS_BODY_TIMEOUT_SECONDS=8\n')
    assert ApiSettings.from_env(env).documents_body_timeout_seconds == 9
    monkeypatch.setenv('API_DOCUMENTS_BODY_TIMEOUT_SECONDS', '7')
    assert ApiSettings.from_env(env).documents_body_timeout_seconds == 7
