"""Provider e lifecycle únicos para os pontos de entrada da aplicação."""
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
import os

from openinference.instrumentation import TraceConfig
from opentelemetry.sdk.trace import TracerProvider

from training_observability.setup import configure_observability


@contextmanager
def production_tracer_provider(env: Mapping[str, str] | None = None) -> Iterator[TracerProvider]:
    """Exporta só com Langfuse configurado; configuração parcial falha sem segredos.

    Mantém spans ADK com entradas/saídas mascaradas e spans manuais existentes.
    O chamador usa explicitamente o provider e o contexto encerra seus recursos.
    """
    values = os.environ if env is None else env
    enabled = any(values.get(key, '').strip() for key in (
        'LANGFUSE_PUBLIC_KEY', 'LANGFUSE_SECRET_KEY'))
    if enabled:
        handle = configure_observability(
            env=values,
            set_global_tracer_provider=False,
            adk_trace_config=TraceConfig(
                hide_inputs=True,
                hide_outputs=True,
                hide_llm_invocation_parameters=True,
            ),
        )
        try:
            yield handle.tracer_provider
        finally:
            handle.shutdown()
    else:
        provider = TracerProvider()
        try:
            yield provider
        finally:
            provider.shutdown()
