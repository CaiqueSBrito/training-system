"""Fábrica do adaptador Procrastinate; esquema aplicado somente pelo operador."""
from alembic.runtime.migration import MigrationContext
from procrastinate import PsycopgConnector
from sqlalchemy import create_engine

from training_lineage.fila import criar_app_fila, kwargs_da_url, FILA_INGESTAO
from .config import WorkerSettings

WORKER_REVISION = '0008'


def create_worker_app(settings: WorkerSettings, *, engine=None, tracer_provider=None):
    owned = engine is None
    if owned:
        engine = create_engine(settings.database_url, hide_parameters=True, pool_pre_ping=True,
            pool_size=settings.concurrency+1, max_overflow=0, pool_timeout=10,
            connect_args={'connect_timeout': 5, 'options': '-c timezone=UTC'})
    try:
        with engine.connect() as conn:
            if MigrationContext.configure(conn).get_current_heads() != (WORKER_REVISION,):
                raise ValueError('Revisão de migração incompatível com o worker')
        app = criar_app_fila(PsycopgConnector(kwargs=kwargs_da_url(settings.database_url),
            min_size=1, max_size=settings.concurrency+2))
        from .temporary import prepare_tmpdir
        prepare_tmpdir(settings.tmpdir)
        from .jobs import register_jobs
        register_jobs(app, engine, settings, tracer_provider=tracer_provider)
        # O criador do engine injetado mantém sua propriedade; CLI fecha só o próprio.
        app.lineage_engine = engine
        app.owns_lineage_engine = owned
        app.worker_defaults.update(queues=[FILA_INGESTAO], concurrency=settings.concurrency)
        return app
    except Exception:
        if owned:
            engine.dispose()
        raise
