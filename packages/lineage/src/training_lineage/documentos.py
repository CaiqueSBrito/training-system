"""Pedidos de documentos: transações curtas, fencing e reconciliação limitada."""
from dataclasses import dataclass, field
from hashlib import sha256
from uuid import UUID

from procrastinate.exceptions import AlreadyEnqueued
from sqlalchemy import Connection, delete, func, insert, select, text, update

from training_contracts.documentos import (
    DocumentoPedido, EstadoPedido, FormatoDocumento, MotivoPedido, MotivoRecusaEnvio,
)
from .fila import enqueue_ingestion
from .tables import document_request as requests, document_request_content as contents


@dataclass(frozen=True)
class LimitesEnvio:
    max_per_window: int = 10
    window_seconds: int = 3600
    max_active: int = 2

    def __post_init__(self):
        if any(type(v) is not int or v <= 0 for v in (self.max_per_window, self.window_seconds, self.max_active)):
            raise ValueError('Limites de envio devem ser inteiros positivos')


class LimiteExcedido(Exception):
    def __init__(self, motivo: MotivoRecusaEnvio):
        self.motivo = MotivoRecusaEnvio(motivo)
        super().__init__(self.motivo.value)


@dataclass(frozen=True)
class PedidoEmProcesso:
    request_id: UUID
    owner_id: str
    filename: str
    format: FormatoDocumento
    sha256: str
    content: bytes = field(repr=False)


@dataclass(frozen=True)
class ResultadoReconciliacao:
    reenfileirados: int
    encerrados: int


def _public(row) -> DocumentoPedido:
    return DocumentoPedido(pedido_id=row['request_id'], nome_arquivo=row['filename'],
        formato=row['format'], tamanho_bytes=row['size_bytes'], estado=row['state'],
        motivo=row['reason'], document_version_id=row['document_version_id'],
        criado_em=row['created_at'], atualizado_em=row['updated_at'])


class DocumentRequestRepository:
    def __init__(self, connection: Connection):
        self.connection = connection

    def lock_owner(self, owner_id: str) -> None:
        self.connection.execute(text('SELECT pg_advisory_xact_lock(28001, hashtext(:owner))'), {'owner': owner_id})

    def check_limits(self, owner_id: str, limites: LimitesEnvio) -> None:
        count = self.connection.scalar(text("""SELECT count(*) FROM document_request
            WHERE owner_id=:owner AND created_at > clock_timestamp()-make_interval(secs => :seconds)"""),
            {'owner': owner_id, 'seconds': limites.window_seconds})
        if count >= limites.max_per_window:
            raise LimiteExcedido(MotivoRecusaEnvio.LIMITE_DE_ENVIOS)
        active = self.connection.scalar(select(func.count()).select_from(requests).where(
            requests.c.owner_id == owner_id, requests.c.state.in_(['pendente', 'processando'])))
        if active >= limites.max_active:
            raise LimiteExcedido(MotivoRecusaEnvio.INGESTOES_SIMULTANEAS)

    def create(self, *, request_id, owner_id, filename, format, data: bytes, job_id) -> DocumentoPedido:
        row = self.connection.execute(insert(requests).values(request_id=request_id,
            owner_id=owner_id, filename=filename, format=str(FormatoDocumento(format)),
            size_bytes=len(data), sha256=sha256(data).hexdigest(), state='pendente', job_id=job_id)
            .returning(requests)).mappings().one()
        self.connection.execute(insert(contents).values(request_id=request_id, content=data))
        return _public(row)

    def get(self, owner_id: str, request_id: UUID) -> DocumentoPedido | None:
        row = self.connection.execute(select(requests).where(requests.c.owner_id == owner_id,
            requests.c.request_id == request_id)).mappings().first()
        return _public(row) if row else None

    def list(self, owner_id: str, *, limit: int = 100) -> list[DocumentoPedido]:
        if not 1 <= limit <= 100:
            raise ValueError('Limite deve ser de 1 a 100')
        rows = self.connection.execute(select(requests).where(requests.c.owner_id == owner_id)
            .order_by(requests.c.created_at.desc(), requests.c.request_id).limit(limit)).mappings()
        return [_public(row) for row in rows]

    def claim(self, request_id: UUID, *, job_id: int, attempt: int = 0) -> PedidoEmProcesso | None:
        row = self.connection.execute(select(requests).where(requests.c.request_id == request_id)
            .with_for_update()).mappings().first()
        if row is None or row['job_id'] != job_id or EstadoPedido(row['state']).terminal or row['attempt'] > attempt:
            return None
        self.connection.execute(update(requests).where(requests.c.request_id == request_id).values(state='processando', attempt=attempt))
        data = self.connection.scalar(select(contents.c.content).where(contents.c.request_id == request_id))
        if data is None:
            raise ValueError('Pedido ativo sem conteúdo')
        return PedidoEmProcesso(row['request_id'], row['owner_id'], row['filename'],
                               FormatoDocumento(row['format']), row['sha256'], bytes(data))

    def touch(self, request_id: UUID, *, job_id: int, attempt: int = 0) -> bool:
        result = self.connection.execute(update(requests).where(requests.c.request_id == request_id,
            requests.c.job_id == job_id, requests.c.attempt == attempt, requests.c.state == 'processando').values(updated_at=func.clock_timestamp()))
        return result.rowcount == 1

    def finish(self, request_id: UUID, *, job_id: int, state: EstadoPedido,
               reason: MotivoPedido | None, document_version_id: str | None,
               allow_pending: bool = False, attempt: int = 0) -> bool:
        state = EstadoPedido(state)
        if not state.terminal:
            raise ValueError('Encerramento exige estado terminal')
        result = self.connection.execute(update(requests).where(requests.c.request_id == request_id,
            requests.c.job_id == job_id, requests.c.attempt == attempt,
            requests.c.state.in_(['pendente', 'processando'] if allow_pending else ['processando']))
            .values(state=state.value, reason=reason.value if reason is not None else None,
                    document_version_id=document_version_id, finished_at=func.clock_timestamp()))
        if result.rowcount != 1:
            return False
        self.connection.execute(delete(contents).where(contents.c.request_id == request_id))
        return True

    def motivo_sem_trechos(self, owner_id: str, document_version_id: str) -> MotivoPedido:
        blocked = self.connection.scalar(text("""SELECT EXISTS (
            SELECT 1 FROM effective_chunk_decision d
            JOIN ingestion_audit_event e ON e.event_id=d.decision_event_id
            WHERE d.owner_id=:owner AND d.document_version_id=:version
              AND e.reason_code IN ('rule_block','judge_block'))"""),
            {'owner': owner_id, 'version': document_version_id})
        return MotivoPedido.INJECAO_DETECTADA if blocked else MotivoPedido.INDISPONIBILIDADE_TEMPORARIA


def reconciliar_pedidos(connection: Connection, *, max_requeues: int = 3,
                       limit: int = 100) -> ResultadoReconciliacao:
    if type(max_requeues) is not int or not 0 <= max_requeues <= 3 or not 1 <= limit <= 100:
        raise ValueError('Limites de reconciliação inválidos')
    rows = connection.execute(text("""SELECT r.request_id, r.job_id, r.requeues, r.attempt FROM document_request r
      WHERE r.state IN ('pendente','processando') AND NOT EXISTS (
        SELECT 1 FROM procrastinate_jobs j WHERE j.id=r.job_id AND j.status IN ('todo','doing'))
      ORDER BY r.created_at, r.request_id LIMIT :limit FOR UPDATE OF r SKIP LOCKED"""), {'limit': limit}).mappings().all()
    repo = DocumentRequestRepository(connection)
    requeued = finished = 0
    for row in rows:
        if row['requeues'] >= max_requeues:
            finished += repo.finish(row['request_id'], job_id=row['job_id'], state=EstadoPedido.FALHOU,
                reason=MotivoPedido.ERRO_INTERNO, document_version_id=None, allow_pending=True, attempt=row['attempt'])
            continue
        try:
            with connection.begin_nested():
                job_id = enqueue_ingestion(connection, row['request_id'])
        except AlreadyEnqueued:
            continue
        connection.execute(update(requests).where(requests.c.request_id == row['request_id']).values(
            job_id=job_id, requeues=row['requeues'] + 1, state='pendente', document_version_id=None, attempt=0))
        requeued += 1
    return ResultadoReconciliacao(requeued, finished)
