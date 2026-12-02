"""T-037: AUT-CSR-002 e preservação de AUT-CSR-001; casos antes do produto."""
import hashlib
import hmac
import secrets

import pytest
from sqlalchemy import text

from api_auth_support import PASSWORD


def recover(api, session):
    response = api.request('GET', '/auth/csrf', session=session)
    assert response.status_code == 200, response.text
    assert response.headers['cache-control'] == 'no-store'
    assert set(response.json()) == {'csrf_token'}
    token = response.json()['csrf_token']
    assert isinstance(token, str) and len(token) == 64
    assert token != session.token
    assert 'set-cookie' not in response.headers
    return token


def mutate(api, session, token, action):
    return api.request('POST', '/auth/' + action, session=session, csrf=token,
                       json={'current_password': PASSWORD, 'new_password': 'nova-senha-segura-987'})


@pytest.mark.parametrize('action', ['logout', 'change-password'])
def test_AUT_CSR_002_reload_recupera_token_para_mutacao(api, alice, action):
    session = api.login('alice@example.com')
    token = recover(api, session)  # somente cookie; nenhum CSRF enviado
    assert mutate(api, session, token, action).status_code == 204
    assert api.me(session).status_code == 401


def test_AUT_CSR_002_duas_abas_nao_invalidam_token(api, alice):
    session = api.login('alice@example.com')
    first = recover(api, session)
    second = recover(api, session)
    assert first == second == session.csrf
    # Operação recusada pela senha atual demonstra que ambos passaram o CSRF,
    # sem encerrar a sessão necessária para a outra aba.
    for token in (first, second, session.csrf):
        response = api.request('POST', '/auth/change-password', session=session, csrf=token,
                               json={'current_password': 'incorreta', 'new_password': PASSWORD})
        assert response.status_code == 400
        assert response.json()['detail'] == 'INVALID_CURRENT_PASSWORD'
    assert mutate(api, session, first, 'logout').status_code == 204


@pytest.mark.parametrize('cookie', [None, 'invalido', 'a' * 43])
def test_AUT_CSR_002_sem_sessao_valida_401_no_store(api, cookie):
    response = api.request('GET', '/auth/csrf', cookie=cookie)
    assert response.status_code == 401
    assert response.headers['cache-control'] == 'no-store'
    assert 'csrf_token' not in response.text


@pytest.mark.parametrize('aging', ["created_at=now()-interval '8 days'", "last_seen_at=now()-interval '2 hours'"])
def test_AUT_CSR_002_sessao_expirada_401(api, alice, database, aging):
    session = api.login('alice@example.com')
    with database.begin() as connection:
        connection.execute(text('UPDATE auth_access_token SET ' + aging))
    assert api.request('GET', '/auth/csrf', session=session).status_code == 401


@pytest.mark.parametrize('action', ['logout', 'change-password'])
def test_AUT_CSR_001_recuperado_de_outra_sessao_recusado(api, alice, action):
    one = api.login('alice@example.com')
    two = api.login('alice@example.com')
    token = recover(api, two)
    assert mutate(api, one, token, action).status_code == 403
    assert api.me(one).status_code == 200
    assert api.me(two).status_code == 200


def test_AUT_CSR_002_post_nao_permitido(api, alice):
    session = api.login('alice@example.com')
    response = api.request('POST', '/auth/csrf', session=session, csrf=session.csrf)
    assert response.status_code == 405
    assert response.headers['cache-control'] == 'no-store'
    assert api.me(session).status_code == 200


@pytest.mark.parametrize('headers', [{'Origin': 'https://outro.example'}, {'Sec-Fetch-Site': 'cross-site'}])
def test_AUT_CSR_002_recuperacao_cross_site_recusada(api, alice, headers):
    session = api.login('alice@example.com')
    response = api.request('GET', '/auth/csrf', session=session, headers=headers)
    assert response.status_code == 403
    assert response.headers['cache-control'] == 'no-store'
    assert 'csrf_token' not in response.text


def test_AUT_CSR_002_hmac_separado_do_segredo_de_tentativas(api, alice, app):
    session = api.login('alice@example.com')
    expected = hmac.new(app.state.settings.csrf_secret.encode(), b'csrf-v1:' + session.token.encode(), 'sha256').hexdigest()
    assert recover(api, session) == expected


def test_AUT_CSR_002_csrf_anterior_ao_upgrade_preservado(api, alice, database):
    session = api.login('alice@example.com')
    old_csrf = secrets.token_urlsafe(32)
    with database.begin() as connection:
        connection.execute(text('UPDATE auth_access_token SET csrf_token=:csrf'),
                           {'csrf': hashlib.sha256(old_csrf.encode()).hexdigest()})
    token = recover(api, session)
    for csrf in (old_csrf, token):
        response = api.request('POST', '/auth/change-password', session=session, csrf=csrf,
                               json={'current_password': 'incorreta', 'new_password': PASSWORD})
        assert response.status_code == 400
        assert response.json()['detail'] == 'INVALID_CURRENT_PASSWORD'
    assert mutate(api, session, old_csrf, 'logout').status_code == 204


def test_AUT_CSR_002_segredo_obrigatorio(monkeypatch, tmp_path):
    from training_api.config import ApiSettings
    monkeypatch.delenv('API_CSRF_SECRET', raising=False)
    with pytest.raises(ValueError, match='API_CSRF_SECRET'):
        ApiSettings(database_url='postgresql+psycopg://localhost/test')
    with pytest.raises(ValueError, match='API_CSRF_SECRET'):
        ApiSettings(database_url='postgresql+psycopg://localhost/test', csrf_secret='  ')
    settings = ApiSettings(database_url='postgresql+psycopg://localhost/test', csrf_secret='valor-privado' * 3)
    assert 'valor-privado' * 3 not in repr(settings)
    for name in ('APP_POSTGRES_DB', 'APP_POSTGRES_USER', 'APP_POSTGRES_PASSWORD'):
        monkeypatch.setenv(name, 'test')
    env = tmp_path / 'api.env'
    env.write_text('API_CSRF_SECRET=' + 'segredo-do-arquivo' * 2 + '\n')
    assert ApiSettings.from_env(env).csrf_secret == 'segredo-do-arquivo' * 2
