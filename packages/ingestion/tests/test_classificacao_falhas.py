"""T-028: classificação explícita autorizada pelo humano, casos antes do código."""
import pytest
import psycopg
from sqlalchemy.exc import OperationalError

from training_ingestion.protocol import DurableIngestionProtocol, IngestionStageError
from training_llm import InjectionJudgeError


@pytest.mark.parametrize('exc,expected', [
    (TimeoutError('private'), ('timeout', None, True)),
    (PermissionError('private'), ('conflict', None, False)),
    (OSError('private'), ('internal', None, False)),
    (ConnectionError('private'), ('storage', None, True)),
    (FileNotFoundError('private'), ('internal', None, False)),
    (psycopg.OperationalError('private'), ('storage', None, True)),
    (OperationalError('select', {}, RuntimeError('private')), ('storage', None, True)),
    (RuntimeError('private'), ('internal', None, False)),
    (ValueError('private'), ('internal', None, False)),
    (KeyError('private'), ('internal', None, False)),
    (AssertionError('private'), ('internal', None, False)),
    (InjectionJudgeError('provider', status_code=503, retryable=True), ('provider', 503, True)),
    (InjectionJudgeError('provider', status_code=400, retryable=False), ('provider', 400, False)),
    (InjectionJudgeError('invalid_output'), ('invalid_output', None, None)),
    (InjectionJudgeError('configuration'), ('configuration', None, None)),
    (InjectionJudgeError('timeout', retryable=True), ('timeout', None, True)),
    (InjectionJudgeError('unsafe_logging'), ('configuration', None, None)),
    (IngestionStageError('storage', retryable=False), ('storage', None, False)),
    (IngestionStageError('conflict', retryable=True), ('conflict', None, True)),
    (IngestionStageError('internal', retryable=False), ('internal', None, False)),
])
def test_T028_explicit_exception_classification(exc, expected):
    assert DurableIngestionProtocol._failure_category(exc) == expected
