from importlib.metadata import requires

from training_llm.retry import record_attempts


def test_llm_declares_otel_api_and_record_attempts_is_importable():
    dependencies = requires('training-llm') or []
    assert any(dependency.lower().startswith('opentelemetry-api') for dependency in dependencies)

    record_attempts('unit-test', 1)
