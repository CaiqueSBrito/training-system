"""Eventos de segurança com esquema fechado, sem entrada bruta nos logs."""
import json
import logging
from datetime import datetime, timezone

from fastapi import HTTPException, Request

from .limits import origin_key

log = logging.getLogger('training_api.security')
log.setLevel(logging.INFO)
if not log.handlers:
    log.addHandler(logging.StreamHandler())
_ACTIONS = {
    ('POST', '/auth/login'): 'login',
    ('POST', '/auth/logout'): 'logout',
    ('POST', '/auth/logout-all'): 'logout_all',
    ('POST', '/auth/change-password'): 'password_change',
    ('DELETE', '/users/me'): 'account_delete',
}


class SecurityEvents:
    """Um evento por resposta relevante, inclusive JSONResponse e recusas pré-rota."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        request = Request(scope)

        async def audited_send(message):
            if message['type'] == 'http.response.start':
                status = message['status']
                route = scope.get('route')
                # Usa o template reconhecido, jamais o caminho fornecido pelo cliente.
                path = getattr(route, 'path', None)
                event = _ACTIONS.get((scope['method'], path))
                if scope['method'] == 'DELETE' and path == '/documents/{pedido_id}':
                    event = 'document_delete'
                if status == 429:
                    event = 'rate_limit'
                elif status == 401:
                    event = 'unauthorized'
                elif status == 403:
                    event = getattr(request.state, 'security_refusal', 'forbidden')
                elif status == 404 and getattr(request.state, 'security_user_key', None):
                    event = 'resource_not_found'
                if event:
                    try:
                        origin = origin_key(request)
                    except HTTPException:
                        origin = None  # Origem ausente/inválida: não inventa identidade.
                    log.info(json.dumps({
                        'timestamp': datetime.now(timezone.utc).isoformat(),
                        'event': event,
                        'result': 'success' if 200 <= status < 300 else 'failure',
                        'status': status,
                        'user_key': getattr(request.state, 'security_user_key', None),
                        'origin_key': origin,
                    }, separators=(',', ':')))
            await send(message)

        await self.app(scope, receive, audited_send)
