"""Regressão T-040/A1: call_llm real do ADK, sem rede nem modelo pago."""

import asyncio
import json
from collections.abc import AsyncGenerator

from google.adk.agents import LlmAgent
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from training_observability import chat_turn_span, production_tracer_provider


INSTRUCTION = "PROMPT-SISTEMA-PRIVADO-T040-A1"
DOCUMENT = "DOCUMENTO-PRIVADO-T040-A1"
OUTPUT = "RESPOSTA-PRIVADA-T040-A1"
SECRET = "sk-t040-a1-sensitive"


class _OfflineModel(BaseLlm):
    """Dublê restrito ao transporte do modelo; o fluxo ADK é real."""

    calls: int = 0

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        self.calls += 1
        assert INSTRUCTION in str(llm_request.config.system_instruction)
        assert DOCUMENT in str(llm_request.contents)
        assert SECRET in str(llm_request.contents)
        yield LlmResponse(
            content=types.Content(role="model", parts=[types.Part(text=OUTPUT)])
        )


def test_call_llm_hides_invocation_and_content_preserves_trace_context(monkeypatch):
    import training_observability.setup as setup

    memory = InMemorySpanExporter()
    monkeypatch.setattr(setup, "build_langfuse_otlp_exporter", lambda config: memory)
    env = {
        "LANGFUSE_HOST": "http://localhost:39999",
        "LANGFUSE_PUBLIC_KEY": "pk-t040-a1",
        "LANGFUSE_SECRET_KEY": SECRET,
        "LANGFUSE_TRACING_ENVIRONMENT": "production",
    }
    model = _OfflineModel(model="offline-t040-a1")
    with production_tracer_provider(env) as provider:
        async def execute():
            sessions = InMemorySessionService()
            await sessions.create_session(
                app_name="t040_a1", user_id="owner-a1", session_id="session-a1"
            )
            runner = Runner(
                app_name="t040_a1",
                agent=LlmAgent(name="private_llm", model=model, instruction=INSTRUCTION),
                session_service=sessions,
            )
            with chat_turn_span(
                "turn-t040-a1", user_id="owner-a1", session_id="session-a1",
                tracer_provider=provider,
            ):
                events = [event async for event in runner.run_async(
                    user_id="owner-a1", session_id="session-a1",
                    new_message=types.Content(
                        role="user", parts=[types.Part(text=DOCUMENT + SECRET)]
                    ),
                )]
            assert model.calls == 1
            assert any(
                part.text == OUTPUT
                for event in events if event.content
                for part in event.content.parts or []
            )

        asyncio.run(execute())
        assert provider.force_flush()
        spans = memory.get_finished_spans()

    root = next(span for span in spans if span.name == "chat_turn")
    invocation = next(span for span in spans if span.name == "invocation [t040_a1]")
    agent = next(span for span in spans if span.name == "agent_run [private_llm]")
    call = next(span for span in spans if span.name == "call_llm")
    assert invocation.parent.span_id == root.context.span_id
    assert agent.parent.span_id == invocation.context.span_id
    assert call.parent.span_id == agent.context.span_id
    assert len({span.context.trace_id for span in spans}) == 1
    for span in (root, invocation):
        assert span.attributes["user.id"] == "owner-a1"
        assert span.attributes["session.id"] == "session-a1"
    assert json.loads(root.attributes["langfuse.trace.metadata.chat_turn_id"]) == "turn-t040-a1"
    for span in spans:
        attrs = dict(span.attributes)
        assert "llm.invocation_parameters" not in attrs
        # OpenInference mantém apenas o marcador de redação, nunca o valor original.
        for key in ("input.value", "output.value"):
            assert attrs.get(key) in (None, "__REDACTED__")
        assert not any(
            key.startswith(("llm.input_messages", "llm.output_messages")) for key in attrs
        )
        for sensitive in (INSTRUCTION, DOCUMENT, OUTPUT, SECRET):
            assert sensitive not in str(attrs)
