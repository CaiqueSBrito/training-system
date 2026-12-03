"""G3 por delegação: casos novos T-043, escritos antes da implementação.

DEP-AUD-001: falhas/sucesso, limites, recusas e ações sem dados sensíveis.
DEP-SEN-001: política no cadastro/troca e revogação isolada das outras sessões.
C9: healthcheck independente da documentação.
"""
import hashlib
import hmac
import json
from datetime import datetime
from uuid import uuid4

import pytest
from starlette.testclient import TestClient
from api_auth_support import PASSWORD, ORIGIN_A


def events(caplog):
    return [json.loads(r.getMessage()) for r in caplog.records if r.name == 'training_api.security']


@pytest.mark.parametrize('password', ['123456789012', 'Password123456', 'xALICE@EXAMPLE.COMx', 'zTrAiNiNg-7788'])
def test_DEP_SEN_001_register_rejects_weak(api, password):
    response = api.register('alice@example.com', password)
    assert response.status_code == 400
    assert response.json()['detail']['code'] == 'REGISTER_INVALID_PASSWORD'
    assert password not in response.text


@pytest.mark.parametrize('password', ['123456789012', 'Password123456', 'xALICE@EXAMPLE.COMx', 'zTrAiNiNg-7788'])
def test_DEP_SEN_001_change_rejects_weak(api, alice, password):
    session = api.login(alice['email'])
    response = api.request('POST', '/auth/change-password', session=session, csrf=session.csrf,
                           json={'current_password': PASSWORD, 'new_password': password})
    assert response.status_code == 400
    assert response.json()['detail']['code'] == 'REGISTER_INVALID_PASSWORD'
    assert api.me(session).status_code == 200


def test_DEP_SEN_001_logout_all_requires_csrf_and_preserves_current_and_other_owner(api, alice, bob):
    one, two = api.login(alice['email']), api.login(alice['email'])
    other = api.login(bob['email'])
    assert api.request('POST', '/auth/logout-all').status_code == 401
    for csrf in (None, two.csrf, 'invalid'):
        assert api.request('POST', '/auth/logout-all', session=one, csrf=csrf).status_code == 403
        assert api.me(two).status_code == 200
    response = api.request('POST', '/auth/logout-all', session=one, csrf=one.csrf)
    assert response.status_code == 204
    assert api.me(two).status_code == 401
    assert api.me(one).status_code == api.me(other).status_code == 200
    assert api.request('POST', '/auth/logout-all', session=one, csrf=one.csrf).status_code == 204


def test_DEP_AUD_001_login_failure_limit_and_privacy(api, app, alice, caplog):
    caplog.set_level('INFO', logger='training_api.security')
    for _ in range(3):
        assert api.login_response(alice['email'], 'errada-privada').status_code == 400
    assert api.login_response(alice['email']).status_code == 429
    rows = events(caplog)
    assert [r['event'] for r in rows] == ['login', 'login', 'login', 'rate_limit']
    assert [r['result'] for r in rows] == ['failure'] * 4
    secret = app.state.settings.attempt_key_secret.encode()
    key = lambda s: hmac.new(secret, s.encode(), hashlib.sha256).hexdigest()
    assert all(r['user_key'] == key(alice['email']) for r in rows)
    assert all(r['origin_key'] == key(ORIGIN_A[0] + '/32') for r in rows)
    assert all(datetime.fromisoformat(r['timestamp']).utcoffset().total_seconds() == 0 for r in rows)
    dumped = json.dumps(rows)
    for private in (alice['email'], PASSWORD, 'errada-privada', ORIGIN_A[0]):
        assert private not in dumped


def test_DEP_AUD_001_actions_and_refusals(api, alice, caplog):
    caplog.set_level('INFO', logger='training_api.security')
    session = api.login(alice['email'])
    assert api.request('GET', '/users/me').status_code == 401
    assert api.request('POST', '/auth/logout', session=session).status_code == 403
    assert api.request('GET', '/auth/csrf', session=session,
                       headers={'Origin': 'https://hostile.example'}).status_code == 403
    assert api.request('GET', f'/documents/{uuid4()}', session=session).status_code == 404
    assert api.request('POST', '/auth/logout-all', session=session, csrf=session.csrf).status_code == 204
    assert api.request('POST', '/auth/change-password', session=session, csrf=session.csrf,
                       json={'current_password': PASSWORD, 'new_password': 'segredo-novo-8462'}).status_code == 204
    session2 = api.login(alice['email'], 'segredo-novo-8462')
    assert api.request('POST', '/auth/logout', session=session2, csrf=session2.csrf).status_code == 204
    rows = events(caplog)
    assert {'login', 'unauthorized', 'csrf_rejected', 'origin_rejected', 'resource_not_found',
            'logout_all', 'password_change', 'logout'} <= {r['event'] for r in rows}
    assert all(r['result'] == 'success' for r in rows if r['status'] in (200, 204))
    dumped = json.dumps(rows)
    for private in (alice['email'], PASSWORD, session.token, session.csrf, 'segredo-novo-8462'):
        assert private not in dumped


def test_C9_healthz_without_openapi(app):
    from dataclasses import replace
    from training_api.app import create_app
    disabled = create_app(replace(app.state.settings, docs_enabled=False))
    with TestClient(disabled) as client:
        assert client.get('/healthz').status_code == 200
        for path in ('/openapi.json', '/docs', '/redoc'):
            assert client.get(path).status_code == 404
    assert disabled.openapi_url is None
    assert app.openapi_url == '/openapi.json'
