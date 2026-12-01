"""T-029: cliente e preparação de estado reais; nenhum worker ou serviço LLM."""
import io
import json
from hashlib import sha256
from urllib.parse import quote
from uuid import uuid4
from zipfile import ZipFile, ZIP_DEFLATED

from sqlalchemy import insert, select, text
from training_contracts.documentos import EstadoPedido, FormatoDocumento, MotivoPedido
from training_lineage import tables as t
from training_lineage.documentos import DocumentRequestRepository
from training_lineage.fila import enqueue_ingestion

from api_auth_support import SESSION_COOKIE

MAX_BYTES = 20 * 1024 * 1024
MARKDOWN = '# Biologia\n\nA membrana controla a entrada de substâncias.'.encode()


def docx(*, bomb=False):
    stream = io.BytesIO()
    with ZipFile(stream, 'w', ZIP_DEFLATED) as archive:
        archive.writestr('[Content_Types].xml', '<Types/>')
        archive.writestr('word/document.xml', b'x' * (2 * 1024 * 1024) if bomb else b'<document/>')
    return stream.getvalue()


def upload(api, session, data=MARKDOWN, name='biologia.md', **kwargs):
    headers = {'X-File-Name': quote(name, safe=''), 'Content-Type': 'application/octet-stream'}
    headers.update(kwargs.pop('headers', {}))
    return api.request('POST', '/documents', session=session, csrf=session.csrf,
                       content=data, headers=headers, **kwargs)


def counts(engine):
    with engine.connect() as connection:
        return tuple(connection.scalar(text(f'SELECT count(*) FROM {table}')) for table in
                     ('document_request', 'document_request_content', 'procrastinate_jobs'))


def seed(engine, owner, state='pendente', reason=None, *, age_seconds=0):
    """Pedido/job reais; estados terminais via repositório, versão com FK real."""
    request_id = uuid4()
    with engine.begin() as connection:
        job_id = enqueue_ingestion(connection, request_id)
        repo = DocumentRequestRepository(connection)
        repo.create(request_id=request_id, owner_id=owner, filename='biologia.md',
                    format=FormatoDocumento.MARKDOWN, data=MARKDOWN, job_id=job_id)
        if state != 'pendente':
            repo.claim(request_id, job_id=job_id)
        if state in ('pronto', 'recusado', 'falhou'):
            version = None
            if state == 'pronto':
                version = uuid4().hex
                connection.execute(insert(t.document_version).values(document_version_id=version,
                    document_id=uuid4().hex, owner_id=owner, sha256=sha256(version.encode()).hexdigest(),
                    parser_version='t029-test-fixture', created_at=text('clock_timestamp()')))
            repo.finish(request_id, job_id=job_id, state=EstadoPedido(state),
                        reason=MotivoPedido(reason) if reason else None, document_version_id=version)
    if age_seconds:
        with engine.begin() as connection:
            # Hora é imutável em UPDATE; simula passado só no banco exclusivo do teste.
            connection.execute(text('ALTER TABLE document_request DISABLE TRIGGER USER'))
            connection.execute(text('UPDATE document_request SET created_at=created_at-make_interval(secs=>:s), '
                                    'updated_at=updated_at-make_interval(secs=>:s) WHERE request_id=:id'),
                               {'s': age_seconds, 'id': request_id})
            connection.execute(text('ALTER TABLE document_request ENABLE TRIGGER USER'))
    return request_id


def raw_upload(app, api, session, chunks, *, length=None, csrf=True, cookie=True):
    """Transporte ASGI instrumentado; não substitui rota, auth ou persistência.

    Blocos de 64 KiB; permite conferir o total entregue e que a cauda não é pedida.
    """
    async def exercise():
        sent, received = [], []
        iterator = iter(chunks)
        async def receive():
            chunk = next(iterator)  # consumir além da cauda é erro do teste
            received.append(len(chunk))
            return {'type': 'http.request', 'body': chunk, 'more_body': True}
        async def send(message):
            sent.append(message)
        headers = [(b'x-file-name', b'biologia.md'), (b'content-type', b'application/octet-stream')]
        if cookie:
            headers.append((b'cookie', f'{SESSION_COOKIE}={session.token}'.encode()))
        if csrf:
            headers.append((b'x-csrf-token', session.csrf.encode()))
        if length is not None:
            headers.append((b'content-length', str(length).encode()))
        scope = {'type': 'http', 'asgi': {'version': '3.0', 'spec_version': '2.3'},
                 'method': 'POST', 'path': '/documents', 'raw_path': b'/documents', 'root_path': '',
                 'scheme': 'https', 'http_version': '1.1', 'query_string': b'', 'headers': headers,
                 'client': ('203.0.113.10', 40000), 'server': ('testserver', 443)}
        await app(scope, receive, send)
        start = next(m for m in sent if m['type'] == 'http.response.start')
        body = b''.join(m.get('body', b'') for m in sent if m['type'] == 'http.response.body')
        return start['status'], json.loads(body), dict(start['headers']), received
    return api.client().portal.call(exercise)
