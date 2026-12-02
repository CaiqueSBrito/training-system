"""Recuperação de heartbeat e de pedidos sem job ativo, ADR-0012."""
import asyncio

from procrastinate.exceptions import AlreadyEnqueued
from training_lineage.documentos import reconciliar_pedidos
from training_lineage.fila import TAREFA_INGESTAO, TAREFA_RECONCILIACAO, FILA_INGESTAO


def register_reconciliation(app, engine):
    @app.periodic(cron='* * * * *', queueing_lock=TAREFA_RECONCILIACAO)
    @app.task(name=TAREFA_RECONCILIACAO, queue=FILA_INGESTAO, priority=10,
              queueing_lock=TAREFA_RECONCILIACAO)
    async def reconciliar(timestamp: int):
        stalled = await app.job_manager.get_stalled_jobs(
            task_name=TAREFA_INGESTAO, seconds_since_heartbeat=120)
        for job in stalled:
            try:
                await app.job_manager.retry_job(job)
            except AlreadyEnqueued:
                # Outro job com mesmo queueing_lock já espera; não duplica.
                continue
        def reconcile_database():
            with engine.begin() as conn:
                return reconciliar_pedidos(conn)
        return await asyncio.to_thread(reconcile_database)


async def recover_stalled_reconciliation(app):
    """Executado na partida; não depende de conseguir executar a tarefa periódica."""
    jobs = await app.job_manager.get_stalled_jobs(task_name=TAREFA_RECONCILIACAO,
                                               seconds_since_heartbeat=120)
    for job in jobs:
        try:
            await app.job_manager.retry_job(job)
        except AlreadyEnqueued:
            continue
