"""Job de ingestão: classificação explícita, fencing e término atômico."""
from dataclasses import dataclass
import logging
import os
from pathlib import Path
from uuid import UUID

import psycopg
from procrastinate import BaseRetryStrategy, RetryDecision
from sqlalchemy.exc import OperationalError

from training_contracts.documentos import (
    detectar_formato, EstadoPedido, FormatoRecusado, MotivoPedido,
)
from training_ingestion import IngestionError
from training_ingestion.protocol import IngestionBusy, IngestionLeaseLost, IngestionStageError
from training_lineage.documentos import DocumentRequestRepository
from training_lineage.fila import TAREFA_INGESTAO, FILA_INGESTAO
from .reconciliation import register_reconciliation
from .isolation import run_bounded, import_path, ResourceRejected, WallTimeExceeded
from .temporary import private_job_directory

log = logging.getLogger(__name__)
TENTATIVAS_INGESTAO = 8


class JobPersistenceFailure(Exception):
    pass


class IngestaoTransitoria(Exception):
    def __init__(self, categoria):
        self.categoria = categoria
        super().__init__('Falha transitória de ingestão')


class TentativasIngestao(BaseRetryStrategy):
    def get_retry_decision(self, *, exception, job):
        if isinstance(exception, IngestaoTransitoria) and job.attempts+1 < TENTATIVAS_INGESTAO:
            return RetryDecision(retry_in={'seconds': min(30*2**job.attempts, 600)})
        return None


@dataclass(frozen=True)
class ClassificacaoFalha:
    category: str
    retryable: bool
    state: EstadoPedido | None
    reason: MotivoPedido | None


# Defaults apenas de IngestionStageError; Busy/LeaseLost têm ramos próprios.
_CATEGORIAS = {
    'provider': True, 'timeout': True, 'storage': True,
    'invalid_output': False, 'configuration': False, 'conflict': False,
    'legacy_insufficient': False, 'stale_generation': False,
    'index_divergent': False, 'internal': False,
}
_RECUSAS_PARSE = {
    'formato_nao_suportado': MotivoPedido.FORMATO_NAO_SUPORTADO,
    'arquivo_vazio': MotivoPedido.ARQUIVO_VAZIO,
    'falha_no_parse': MotivoPedido.ARQUIVO_INVALIDO,
    'documento_sem_texto': MotivoPedido.DOCUMENTO_SEM_TEXTO,
    'tabela_excede_teto': MotivoPedido.CONTEUDO_NAO_SUPORTADO,
    'teto_menor_que_codepoint': MotivoPedido.CONTEUDO_NAO_SUPORTADO,
}
_ERROS_PARSE = {'dono_invalido', 'tamanho_excedido'}


def _failure(category, retryable=False):
    if retryable:
        return ClassificacaoFalha(category, True, None, None)
    return ClassificacaoFalha(category, False, EstadoPedido.FALHOU, MotivoPedido.ERRO_INTERNO)


def classificar_falha(exc: Exception) -> ClassificacaoFalha:
    if isinstance(exc, WallTimeExceeded):
        return _failure('timeout', True)
    if isinstance(exc, ResourceRejected):
        return _failure('internal')
    if isinstance(exc, FormatoRecusado):
        return ClassificacaoFalha('format', False, EstadoPedido.RECUSADO, exc.motivo)
    if isinstance(exc, IngestionError):
        code = str(exc).partition(':')[0]
        if code in _RECUSAS_PARSE:
            return ClassificacaoFalha('parse', False, EstadoPedido.RECUSADO, _RECUSAS_PARSE[code])
        if code in _ERROS_PARSE:
            return _failure('configuration')
        return _failure('internal')
    if isinstance(exc, IngestionBusy):
        return _failure('conflict', True)
    if isinstance(exc, IngestionLeaseLost):
        return _failure('stale_generation', True)
    if isinstance(exc, IngestionStageError):
        if exc.category not in _CATEGORIAS:
            return _failure('internal')
        retryable = _CATEGORIAS[exc.category] if exc.retryable is None else exc.retryable is True
        # internal identifica bug; não adquire novas tentativas por omissão.
        return _failure(exc.category, retryable if exc.category != 'internal' else False)
    if isinstance(exc, TimeoutError):
        return _failure('timeout', True)
    if isinstance(exc, PermissionError):
        return _failure('conflict')
    import errno
    if isinstance(exc, (ConnectionError, OperationalError, psycopg.OperationalError)):
        return _failure('storage', True)
    if isinstance(exc, OSError) and exc.errno in {errno.EIO, errno.ENOSPC, errno.EAGAIN, errno.EMFILE, errno.ENFILE}:
        return _failure('storage', True)
    return _failure('internal')


def register_jobs(app, engine, settings, *, tracer_provider=None):
    @app.task(name=TAREFA_INGESTAO, queue=FILA_INGESTAO, pass_context=True, retry=TentativasIngestao())
    def ingerir_pedido(context, *, request_id: str):
        try:
            # Nenhum texto, nome de arquivo, credencial ou exceção bruta no span.
            from opentelemetry import trace
            tracer = (tracer_provider or trace.get_tracer_provider()).get_tracer('training_worker')
            with tracer.start_as_current_span('worker_ingestion',
                    attributes={'training.job.id': context.job.id, 'training.job.attempt': context.job.attempts},
                    record_exception=False, set_status_on_exception=False) as span:
                try:
                    return execute_request(context, request_id=request_id)
                except Exception:
                    span.set_attribute('training.job.failed', True)
                    raise
        except IngestaoTransitoria:
            raise
        except Exception as exc:
            log.error('Job interrompido: categoria=internal tipo=%s', type(exc).__name__)
            raise JobPersistenceFailure('Falha interna do job') from None

    def execute_request(context, *, request_id: str):
        request = UUID(request_id)
        job_id = context.job.id
        attempt = context.job.attempts
        if context.job.attempts >= TENTATIVAS_INGESTAO:
            with engine.begin() as conn:
                repo = DocumentRequestRepository(conn)
                if repo.claim(request, job_id=job_id, attempt=attempt) is None:
                    return
                if not repo.finish(request, job_id=job_id, attempt=attempt, state=EstadoPedido.FALHOU,
                    reason=MotivoPedido.ERRO_INTERNO, document_version_id=None, allow_pending=True):
                    return
            return
        with engine.begin() as conn:
            pedido = DocumentRequestRepository(conn).claim(request, job_id=job_id, attempt=attempt)
        if pedido is None:
            return
        state = reason = version = failure = None
        try:
            detected = detectar_formato(pedido.content, pedido.filename, limites=settings.docx_limits,
                                        verificar_descompressao=True)
            if detected != pedido.format:
                raise FormatoRecusado(MotivoPedido.FORMATO_NAO_SUPORTADO)
            with private_job_directory(settings.tmpdir) as directory:
                os.chmod(directory, 0o700)
                path = Path(directory) / ('documento' + detected.extensao)
                descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                with os.fdopen(descriptor, 'wb') as stream:
                    stream.write(pedido.content)
                from training_ingestion import indexing
                result = run_bounded('training_worker.isolation:ingest_child',
                    (str(path), pedido.owner_id, str(request), settings, import_path(indexing.GeminiModels)), settings)
            version = result['version']
            if result['chunks']:
                state = EstadoPedido.PRONTO
            else:
                with engine.connect() as conn:
                    reason = DocumentRequestRepository(conn).motivo_sem_trechos(pedido.owner_id, version)
                state = EstadoPedido.RECUSADO if reason == MotivoPedido.INJECAO_DETECTADA else EstadoPedido.FALHOU
        except Exception as exc:
            failure = classificar_falha(exc)
            # Só categoria e tipo, nunca str(exc), conteúdo ou traceback.
            log.warning('Ingestão interrompida: categoria=%s tipo=%s', failure.category, type(exc).__name__)
        # Fora do except: Procrastinate não recebe a cadeia de exceções do fornecedor.
        if failure is not None:
            if failure.retryable and context.job.attempts+1 < TENTATIVAS_INGESTAO:
                with engine.begin() as conn:
                    if not DocumentRequestRepository(conn).touch(request, job_id=job_id, attempt=attempt):
                        return
                raise IngestaoTransitoria(failure.category) from None
            state = EstadoPedido.FALHOU if failure.retryable else failure.state
            reason = MotivoPedido.INDISPONIBILIDADE_TEMPORARIA if failure.retryable else failure.reason
        with engine.begin() as conn:
            if not DocumentRequestRepository(conn).finish(request, job_id=job_id, attempt=attempt,
                state=state, reason=reason, document_version_id=version):
                return
    register_reconciliation(app, engine)
