"""Adaptador de documentos: bytes limitados e pedido/fila na mesma transação."""
from io import BytesIO
from typing import Annotated
import logging
import re
from urllib.parse import unquote_to_bytes
from uuid import UUID, uuid4

from anyio import fail_after, to_thread
from fastapi import APIRouter, Depends, HTTPException, Path, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from training_contracts.documentos import (
    DocumentoPedido, ListaDocumentos, RecusaEnvio, LimitesDocx,
    FormatoRecusado, detectar_formato, normalizar_nome_arquivo,
)
from training_lineage.documentos import DocumentRequestRepository, LimiteExcedido, LimitesEnvio
from training_lineage.fila import enqueue_ingestion

from .auth import current_owner_id
from .csrf import require_csrf

router = APIRouter()
log = logging.getLogger(__name__)
_INVALID_PERCENT = re.compile(r'%(?![0-9A-Fa-f]{2})')


class DocumentsNoStore:
    """Respostas privadas de documentos e recuperação CSRF, inclusive erros."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get('path', '') if scope['type'] == 'http' else ''
        root = scope.get('root_path', '')
        # ASGI path pode incluir root_path; remove só em fronteira de segmento.
        if root and (path == root or path.startswith(root + '/')):
            path = path[len(root):]
        if path not in ('/documents', '/auth/csrf') and not path.startswith('/documents/'):
            return await self.app(scope, receive, send)
        async def private_send(message):
            if message['type'] == 'http.response.start':
                message = dict(message)
                message['headers'] = [(k, v) for k, v in message.get('headers', [])
                                      if k.lower() != b'cache-control'] + [(b'cache-control', b'no-store')]
            await send(message)
        await self.app(scope, receive, private_send)


def refusal(status, reason):
    return JSONResponse(RecusaEnvio(motivo=reason).model_dump(mode='json'), status_code=status,
                        headers={'Cache-Control': 'no-store'})


def limits(settings):
    return LimitesEnvio(settings.documents_max_per_window, settings.documents_window_seconds,
                        settings.documents_max_active_per_owner)


def precheck(engine, owner, settings):
    with engine.connect() as connection:
        DocumentRequestRepository(connection).check_limits(owner, limits(settings))


def store(engine, owner, settings, name, data):
    format = detectar_formato(data, name, limites=LimitesDocx(
        max_entradas=settings.documents_docx_max_entradas,
        max_total_descomprimido=settings.documents_docx_max_total_bytes,
        max_razao=settings.documents_docx_max_razao), verificar_descompressao=False)
    with engine.begin() as connection:
        repo = DocumentRequestRepository(connection)
        repo.lock_owner(owner)
        repo.check_limits(owner, limits(settings))
        request_id = uuid4()
        job_id = enqueue_ingestion(connection, request_id)
        return repo.create(request_id=request_id, owner_id=owner, filename=name,
                           format=format, data=data, job_id=job_id)


class UploadError(BaseModel):
    detail: str


async def read_upload_body(request: Request, maximum: int) -> bytes | None:
    """Acumula até teto+1; BytesIO entrega seu buffer como bytes sem cópia no CPython.

    O buffer não é escrito depois de getvalue, evitando copy-on-write de 20 MiB.
    None sinaliza tamanho excedido sem continuar consumindo o stream.
    """
    with BytesIO() as buffer:
        async for chunk in request.stream():
            remaining = maximum + 1 - buffer.tell()
            buffer.write(memoryview(chunk)[:remaining])
            if buffer.tell() > maximum:
                return None
        return buffer.getvalue()


@router.post('/documents', status_code=202, response_model=DocumentoPedido,
             dependencies=[Depends(require_csrf)],
             responses={**{code: {'model': RecusaEnvio} for code in (400, 413, 415, 429)},
                        408: {'model': UploadError, 'description': 'Prazo total de recepção excedido'},
                        503: {'model': UploadError,
                              'description': 'Orçamento de envios ou banco/fila indisponível',
                              'headers': {'Retry-After': {'description': 'Segundos até nova tentativa; presente quando o orçamento está cheio',
                                                          'schema': {'type': 'string'}}}}})
async def upload_document(request: Request, owner: str = Depends(current_owner_id)):
    settings = request.app.state.settings
    engine = request.app.state.lineage_engine
    # Request não declara body: sessão/CSRF terminam antes de qualquer leitura.
    declared = request.headers.get('content-length')
    if declared is not None:
        try:
            if int(declared) > settings.documents_max_bytes:
                return refusal(413, 'tamanho_excedido')
        except ValueError:
            pass  # Contagem do stream continua obrigatória sem tamanho confiável.
    encoded = request.headers.get('x-file-name', '')
    try:
        if not encoded or not encoded.isascii() or _INVALID_PERCENT.search(encoded):
            raise ValueError()
        name = normalizar_nome_arquivo(unquote_to_bytes(encoded).decode('utf-8', errors='strict'))
    except (ValueError, UnicodeError):
        return refusal(400, 'nome_arquivo_invalido')
    budget = request.app.state.document_uploads
    # Admissão sem await: o mesmo dono não ocupa outra vaga global.
    with request.app.state.document_upload_lock:
        if owner in request.app.state.document_upload_owners:
            return refusal(429, 'ingestoes_simultaneas')
        if not budget.acquire(blocking=False):
            raise HTTPException(503, 'Envios temporariamente indisponíveis', headers={'Retry-After': '1'})
        request.app.state.document_upload_owners.add(owner)
    try:
        await to_thread.run_sync(precheck, engine, owner, settings)
        try:
            with fail_after(settings.documents_body_timeout_seconds):
                data = await read_upload_body(request, settings.documents_max_bytes)
        except TimeoutError:
            return JSONResponse({'detail': 'Prazo de recepção do documento excedido'}, status_code=408,
                                headers={'Cache-Control': 'no-store'})
        if data is None:
            return refusal(413, 'tamanho_excedido')
        return await to_thread.run_sync(store, engine, owner, settings, name, data)
    except LimiteExcedido as exc:
        return refusal(429, exc.motivo)
    except FormatoRecusado as exc:
        return refusal(415, exc.motivo.value)
    except Exception as exc:
        # Nunca inclui SQL, bytes, nomes ou mensagem de driver na resposta/log.
        log.warning('Envio interrompido tipo=%s', type(exc).__name__)
        raise HTTPException(503, 'Não foi possível receber o documento') from None
    finally:
        with request.app.state.document_upload_lock:
            request.app.state.document_upload_owners.discard(owner)
            budget.release()


def read_documents(engine, owner, request_id=None):
    with engine.connect() as connection:
        repo = DocumentRequestRepository(connection)
        if request_id is None:
            return ListaDocumentos(documentos=repo.list(owner))
        return repo.get(owner, request_id)


@router.get('/documents', response_model=ListaDocumentos)
async def list_documents(request: Request, owner: str = Depends(current_owner_id)):
    return await to_thread.run_sync(read_documents, request.app.state.lineage_engine, owner)


@router.get('/documents/{pedido_id}', response_model=DocumentoPedido)
async def get_document(pedido_id: Annotated[str, Path(json_schema_extra={'format': 'uuid'})], request: Request, owner: str = Depends(current_owner_id)):
    try:
        pedido_id = UUID(pedido_id)
    except ValueError:
        raise HTTPException(404, 'Not Found') from None
    result = await to_thread.run_sync(read_documents, request.app.state.lineage_engine, owner, pedido_id)
    if result is None:
        raise HTTPException(404, 'Not Found')
    return result
