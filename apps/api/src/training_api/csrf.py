"""CSRF de sessão: autenticação obrigatória antes da comparação constante."""

import secrets

from fastapi import Depends, HTTPException, Request
from fastapi_users.authentication.strategy.db import DatabaseStrategy

from .auth import SESSION_COOKIE, current_user, get_strategy, session_csrf
from .database import User
from .limits import digest


async def require_csrf(
    request: Request,
    user: User = Depends(current_user),
    strategy: DatabaseStrategy = Depends(get_strategy),
) -> None:
    if request.method not in ('POST', 'PUT', 'PATCH', 'DELETE'):
        return
    token = await strategy.database.get_by_token(request.cookies[SESSION_COOKIE])
    await strategy.database.session.commit()
    supplied = request.headers.get('X-CSRF-Token', '')
    if token is None or not supplied or len(supplied) > 64:
        request.state.security_refusal = 'csrf_rejected'
        raise HTTPException(403, 'CSRF token inválido')
    # Compara digests ASCII de tamanho fixo, inclusive para entrada não ASCII.
    supplied_digest = digest(supplied)
    derived_digest = digest(session_csrf(request.cookies[SESSION_COOKIE],
                                         request.app.state.settings.csrf_secret))
    derived_valid = secrets.compare_digest(supplied_digest, derived_digest)
    # Compatibilidade com sessões anteriores: recuperar não revoga tokens de abas.
    stored_valid = secrets.compare_digest(supplied_digest, token.csrf_token)
    if not (derived_valid | stored_valid):
        request.state.security_refusal = 'csrf_rejected'
        raise HTTPException(403, 'CSRF token inválido')
