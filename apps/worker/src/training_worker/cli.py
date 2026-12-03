"""Processo worker; SIGTERM aguarda a tarefa corrente sem prazo artificial."""
import argparse
import asyncio
import logging

from training_llm import read_settings
from training_observability import production_tracer_provider

from .app import create_worker_app
from .config import WorkerSettings


async def serve(settings, *, once=False):
    with production_tracer_provider(read_settings(settings.env_file)) as provider:
        app = create_worker_app(settings, tracer_provider=provider)
        try:
            async with app.open_async():
                from .reconciliation import recover_stalled_reconciliation
                await recover_stalled_reconciliation(app)
                await app.run_worker_async(wait=not once)
        finally:
            if app.owns_lineage_engine:
                app.lineage_engine.dispose()


def main(argv=None):
    parser = argparse.ArgumentParser(description='Worker de documentos (ADR-0012)')
    parser.add_argument('--env-file', default='.env')
    parser.add_argument('--once', action='store_true', help='Drena somente os jobs já vencidos e encerra')
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format='%(levelname)s %(message)s')
    try:
        asyncio.run(serve(WorkerSettings.from_env(args.env_file), once=args.once))
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception:
        # A CLI nunca escreve URL, credencial ou traceback de SDK/banco.
        logging.getLogger(__name__).error('Worker interrompido: configuração ou infraestrutura indisponível')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
