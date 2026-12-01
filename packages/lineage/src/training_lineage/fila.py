"""Fila ADR-0012: enqueue atômico na conexão de negócio, sem pool adicional."""
from uuid import UUID

import procrastinate
from sqlalchemy import Connection, URL

from .config import database_url

TAREFA_INGESTAO = 'training.documentos.ingerir_pedido'
TAREFA_RECONCILIACAO = 'training.documentos.reconciliar'
FILA_INGESTAO = 'documentos'


def criar_app_fila(connector: procrastinate.BaseConnector) -> procrastinate.App:
    return procrastinate.App(connector=connector)


def kwargs_da_url(url: URL) -> dict[str, object]:
    return dict(host=url.host, port=url.port or 5432, dbname=url.database,
                user=url.username, password=url.password, connect_timeout=5,
                options='-c timezone=UTC')


def conexao_fila_kwargs(env_file='.env') -> dict[str, object]:
    return kwargs_da_url(database_url(env_file))


# Nunca aberto: defer com connection externa não utiliza o pool do conector.
_enqueue_app = criar_app_fila(procrastinate.SyncPsycopgConnector())


def enqueue_ingestion(connection: Connection, request_id: UUID) -> int:
    if not connection.in_transaction():
        raise ValueError('Enfileiramento exige transação aberta')
    request_id = UUID(str(request_id))
    key = f'document_request:{request_id}'
    return _enqueue_app.configure_task(name=TAREFA_INGESTAO, queue=FILA_INGESTAO,
        lock=key, queueing_lock=key,
        connection=connection.connection.driver_connection).defer(request_id=str(request_id))
