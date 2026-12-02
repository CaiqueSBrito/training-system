"""Supervisor spawn: limites de recursos e IPC JSON sem texto de exceção."""
import importlib
import json
import multiprocessing
import os
import resource
import signal
from threading import Lock

_SPAWN_ENV_LOCK = Lock()
_NATIVE_THREADS = ('OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'OPENBLAS_NUM_THREADS')


class ResourceRejected(Exception):
    """Falha de recurso/supervisão; não demonstra conteúdo inválido."""


class WallTimeExceeded(ResourceRejected):
    """Supervisor confirmou vencimento do prazo da ingestão integral."""


class _ResourceSignal(BaseException):
    pass


def import_path(value):
    return value.__module__ + ':' + value.__qualname__


def _resolve(path):
    module, name = path.split(':', 1)
    value = importlib.import_module(module)
    for component in name.split('.'):
        value = getattr(value, component)
    return value


def _resource_signal(signum, frame):
    raise _ResourceSignal()


def _is_memory_error(exc):
    seen = set()
    while exc is not None and id(exc) not in seen:
        if isinstance(exc, (MemoryError, _ResourceSignal)):
            return True
        seen.add(id(exc))
        exc = exc.__context__
    return False


def _child(sender, target, args, settings, parent_pid):
    # Linux: não deixar parse órfão quando o worker pai é morto.
    try:
        import ctypes
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.prctl(1, signal.SIGKILL, 0, 0, 0) != 0 or os.getppid() != parent_pid:
            os._exit(70)
        # Evita pools de threads nativas por documento; não altera modelos.
        for key in _NATIVE_THREADS:
            os.environ[key] = '1'
        resource.setrlimit(resource.RLIMIT_DATA, (settings.memory_bytes, settings.memory_bytes))
        resource.setrlimit(resource.RLIMIT_AS, (settings.address_space_bytes, settings.address_space_bytes))
        resource.setrlimit(resource.RLIMIT_CPU, (settings.cpu_seconds, settings.cpu_seconds))
        resource.setrlimit(resource.RLIMIT_FSIZE, (settings.file_bytes, settings.file_bytes))
        signal.signal(signal.SIGXFSZ, _resource_signal)
        signal.signal(signal.SIGXCPU, _resource_signal)
        result = _resolve(target)(*args)
        sender.send_bytes(json.dumps({'result': result}).encode())
    except BaseException as exc:
        # Tipos/códigos conhecidos apenas, sem repr/mensagem/traceback do parser/SQL.
        from training_ingestion import IngestionError
        from training_ingestion.protocol import IngestionStageError, IngestionBusy, IngestionLeaseLost, DurableIngestionProtocol
        if _is_memory_error(exc):
            payload = {'resource': True}
        elif isinstance(exc, IngestionStageError):
            categories = {'provider','invalid_output','timeout','configuration','storage','conflict',
                          'legacy_insufficient','stale_generation','index_divergent','internal'}
            payload = {'stage': exc.category if exc.category in categories else 'internal', 'retryable': exc.retryable}
        elif isinstance(exc, IngestionError):
            code = str(exc).partition(':')[0]
            allowed = {'formato_nao_suportado','arquivo_vazio','falha_no_parse','documento_sem_texto',
                       'tabela_excede_teto','teto_menor_que_codepoint','dono_invalido','tamanho_excedido'}
            payload = {'parse': code if code in allowed else 'internal'}
        elif isinstance(exc, IngestionBusy):
            payload = {'busy': True}
        elif isinstance(exc, IngestionLeaseLost):
            payload = {'lease': True}
        else:
            category, _, retryable = DurableIngestionProtocol._failure_category(exc)
            payload = {'stage': category, 'retryable': retryable}
        try:
            sender.send_bytes(json.dumps(payload).encode())
        except BaseException:
            pass
    finally:
        sender.close()


def run_bounded(target, args, settings):
    context = multiprocessing.get_context('spawn')
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(target=_child, args=(sender, target, args, settings, os.getpid()))
    try:
        try:
            # As variáveis precisam existir antes do bootstrap spawn importar numpy.
            # Janela protegida somente durante start; ambiente original é restaurado.
            with _SPAWN_ENV_LOCK:
                previous = {key: os.environ.get(key) for key in _NATIVE_THREADS}
                try:
                    for key in _NATIVE_THREADS:
                        os.environ[key] = '1'
                    process.start()
                finally:
                    for key, value in previous.items():
                        if value is None:
                            os.environ.pop(key, None)
                        else:
                            os.environ[key] = value
            sender.close()
            process.join(settings.wall_seconds)
            if process.is_alive():
                process.kill()
                process.join()
                raise WallTimeExceeded() from None
            # Não inferir OOM/CPU a partir do sinal: todas as mortes sem
            # diagnóstico são falhas internas definitivas.
            if process.exitcode != 0 or not receiver.poll():
                raise ResourceRejected() from None
            payload = json.loads(receiver.recv_bytes(16384))
            if not isinstance(payload, dict):
                raise ResourceRejected() from None
        except ResourceRejected:
            raise
        except Exception:
            # Falha de start/join/IPC não comprova timeout nem conteúdo inválido.
            raise ResourceRejected() from None
        if payload.get('resource'):
            raise ResourceRejected() from None
        if 'result' in payload:
            return payload['result']
        from training_ingestion import IngestionError
        from training_ingestion.protocol import IngestionStageError, IngestionBusy, IngestionLeaseLost
        if 'stage' in payload:
            raise IngestionStageError(payload['stage'], retryable=payload['retryable']) from None
        if 'parse' in payload:
            raise IngestionError(payload['parse']) from None
        if payload.get('busy'):
            raise IngestionBusy() from None
        if payload.get('lease'):
            raise IngestionLeaseLost() from None
        raise ResourceRejected() from None
    finally:
        sender.close()
        receiver.close()
        if process.pid is not None:
            if process.is_alive():
                process.kill();process.join()
            process.close()


def ingest_child(path, owner_id, document_id, settings, model_factory):
    # Mesma sequência pública de ingest_document, com parser limitado explícito.
    from sqlalchemy import create_engine
    from qdrant_client import QdrantClient
    from training_llm import ModelSettings
    from training_ingestion import Ingestor, DoclingParser
    from training_ingestion.indexing import IndexingPipeline, QdrantIndex
    engine = create_engine(settings.database_url, hide_parameters=True, pool_size=1, max_overflow=0,
        connect_args={'connect_timeout': 5, 'options': '-c timezone=UTC'})
    model = client = None
    try:
        config = ModelSettings.from_env(settings.env_file)
        model = _resolve(model_factory)(config)
        client = QdrantClient(url=config.qdrant_url, api_key=config.qdrant_api_key, cloud_inference=True)
        pipeline = IndexingPipeline(model, QdrantIndex(client, config))
        parser = DoclingParser(document_timeout=settings.document_timeout,
            max_num_pages=settings.max_num_pages, max_file_size=settings.max_file_size)
        result = Ingestor(engine, parser=parser, processor=pipeline).ingest(path, owner_id, document_id=document_id)
        return {'version': result.version.document_version_id, 'chunks': len(result.chunks)}
    finally:
        if client is not None:
            client.close()
        if model is not None:
            model.client.close()
        engine.dispose()
