"""Casos ASGI novos T-043: exclusões e recusas sem ler corpos ou emitir PII."""
import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException, Request
from starlette.testclient import TestClient


@pytest.mark.parametrize('path,event', [('/users/me', 'account_delete'),
                                         ('/documents/{pedido_id}', 'document_delete')])
@pytest.mark.parametrize('status', [204, 403, 404])
def test_DEP_AUD_001_delete_events_closed_schema(caplog, path, event, status):
    from training_api.security import SecurityEvents
    app = FastAPI()
    app.state.settings = SimpleNamespace(attempt_key_secret='s' * 32)
    app.add_middleware(SecurityEvents)

    @app.delete(path)
    async def remove(request: Request):
        request.state.security_user_key = 'a' * 64
        if status != 204:
            raise HTTPException(status, 'private detail never logged')
        from fastapi import Response
        return Response(status_code=204)

    caplog.set_level('INFO', logger='training_api.security')
    with TestClient(app, client=('203.0.113.7', 4000)) as client:
        response = client.delete(path.replace('{pedido_id}', 'private-id'),
                                 headers={'Cookie': 'private-cookie', 'X-CSRF-Token': 'private-csrf',
                                          'X-File-Name': 'private-name'})
    assert response.status_code == status
    records = [json.loads(r.getMessage()) for r in caplog.records if r.name == 'training_api.security']
    assert len(records) == 1
    row = records[0]
    assert row['event'] == ({403: 'forbidden', 404: 'resource_not_found'}.get(status, event))
    assert row['result'] == ('success' if status == 204 else 'failure')
    assert set(row) == {'timestamp', 'event', 'result', 'status', 'user_key', 'origin_key'}
    assert 'private' not in json.dumps(records)
